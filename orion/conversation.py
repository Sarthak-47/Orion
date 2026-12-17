"""One conversation: history, streaming the brain's reply into the voice, timing.

Kept free of audio and model imports so it can be tested with fakes.
"""

from __future__ import annotations

import itertools
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from orion.brain.base import Brain, Message, ToolCall
from orion.brain.persona import system_prompt, turn_hint
from orion.fillers import FillerPicker, wants_filler
from orion.speech_text import SentenceStream, strip_thinking
from orion.tools.router import CLAIM, PROMISE


class Voice(Protocol):
    on_first_audio: Callable[[], None] | None

    def say(self, sentence: str) -> None: ...

    def stop(self) -> None: ...


class ToolHost(Protocol):
    """What the conversation needs to use tools; the app implements it with the gatekeeper."""

    def schemas(self, *texts: str) -> list[dict]: ...

    def run(self, call: ToolCall, reason: str, context: str = "") -> str: ...


MAX_HISTORY_MESSAGES = 200  # older messages are dropped for good (they're in memory if it is on)
EARLIER_MAX = 8  # earlier requests listed in the system prompt once they leave the history
EARLIER_CHARS = 90
# The brain reads 4096 tokens at most and Ollama silently cuts what doesn't fit, so long answers in the
# history (a whole document, say) must not push out the rules or the question.
HISTORY_CHARS = 4000
MAX_TOOL_ROUNDS = 3  # tool calls per question, so a confused model can't loop
NUDGE = "(You answered without calling a tool. Call the right tool now, then answer briefly from its result.)"
CANT_CHECK = "Sorry, I couldn't check that properly just now."
CANT_DO = "Sorry, sir, I can't do that yet."
CLAIM_NUDGE = (
    "(You said you did something, but no tool ran, so it did not happen. If one of your tools can do it, "
    "call it now. If not, say plainly and briefly that you can't do that yet. Never claim an action you didn't do.)"
)
_SENTENCE_END = re.compile(r"(?<=[.!?।])\s+")


def _unverified(text: str) -> bool:
    """For a question that needed a tool, before the tool ran: anything but a question back
    ("Which city?") is an answer from imagination or memory, not from the tool."""
    return "?" not in text or bool(re.search(r"\d|°", text)) or bool(PROMISE.search(text))


@dataclass
class Timing:
    """Seconds from the end of the user's turn to each milestone."""

    first_text: float | None = None
    first_audio: float | None = None
    total: float | None = None


@dataclass
class Trace:
    """Everything about one request, for the "What ORION sees" panel."""

    question: str  # as the brain saw it (after masking)
    messages: list[Message] = field(default_factory=list)  # the exact input, including tool rounds
    tools_offered: list[str] = field(default_factory=list)
    tool_calls: list[tuple[str, dict, str]] = field(default_factory=list)  # (tool, arguments, result)
    nudges: int = 0  # times the brain was told to really use a tool
    reply: str = ""
    timing: Timing = field(default_factory=Timing)
    fast_path: str = ""  # the command, if the fast path answered without the brain
    at: float = field(default_factory=time.time)


@dataclass
class Conversation:
    brain: Brain
    voice: Voice | None = None
    history_turns: int = 10
    history: list[Message] = field(default_factory=list)
    on_text: Callable[[str], None] = lambda _chunk: None
    tools: ToolHost | None = None
    # Hides phone/card/OTP/Aadhaar/PAN numbers before the brain or the history sees them.
    mask: Callable[[str], str] = lambda text: text
    # The last request, for the "What ORION sees" panel; on_trace is called when a new one is done.
    last_trace: Trace | None = None
    on_trace: Callable[[Trace], None] = lambda _trace: None
    fillers: FillerPicker = field(default_factory=FillerPicker)
    mail_connected: bool = False  # mail and calendar tools are there (tells the brain it can use them)
    mail_send: bool = False  # sending is switched on (Phase 6): always through a confirmation card
    mail_invite: bool = False  # invitations are switched on (Phase 9): also through a confirmation card
    # Memory: what ORION remembers that matters for a question (None: memory is off).
    memory_for: Callable[[str], list[str]] | None = None

    def record(self, trace: Trace) -> None:
        self.last_trace = trace
        self.on_trace(trace)

    def earlier_requests(self) -> list[str]:
        """The user's requests that no longer fit in the history: the cheap summary of old turns
        (no extra brain call, so it never delays an answer)."""
        older = self.history[: len(self.history) - len(self.recent_history())]
        asked = [m["content"] for m in older if m["role"] == "user"][-EARLIER_MAX:]
        return [" ".join(a.split())[:EARLIER_CHARS] for a in asked]

    def recent_history(self) -> list[Message]:
        """The newest turns that fit, whole turns only: at most history_turns and HISTORY_CHARS."""
        start, used = len(self.history), 0
        while start >= 2 and len(self.history) - start < 2 * self.history_turns:
            used += sum(len(m["content"]) for m in self.history[start - 2 : start])
            if used > HISTORY_CHARS:
                break
            start -= 2
        return self.history[start:]

    def remembered(self, user_text: str) -> list[str]:
        if self.memory_for is None:
            return []
        try:
            return self.memory_for(user_text)
        except Exception:  # memory is an extra: never let it stop an answer
            return []

    def messages_for(self, user_text: str, tool_hint: str = "") -> list[Message]:
        recent = self.recent_history()
        # Reminders go only to the brain; history keeps the plain question.
        reminders = (f"({tool_hint})\n" if tool_hint else "") + turn_hint(user_text)
        prompt = system_prompt(
            mail=self.mail_connected,
            mail_send=self.mail_connected and self.mail_send,
            mail_invite=self.mail_connected and self.mail_invite,
            memory=self.memory_for is not None,
            memories=self.remembered(user_text),
            earlier=self.earlier_requests(),
        )
        return [
            {"role": "system", "content": prompt},
            *recent,
            {"role": "user", "content": user_text + "\n\n" + reminders},
        ]

    def ask(
        self,
        user_text: str,
        turn_ended_at: float | None = None,
        cancelled: Callable[[], bool] = lambda: False,
        speak: bool = True,
    ) -> tuple[str, Timing]:
        """Send one user turn; speak and return the reply with its timing.

        `cancelled` is checked between chunks; when it returns True the reply stops early.
        With speak=False the reply is only shown, not spoken (Quiet mode).
        """
        start = turn_ended_at if turn_ended_at is not None else time.perf_counter()
        timing = Timing()
        user_text = self.mask(user_text)
        voice = self.voice if speak else None
        if voice is not None:
            voice.on_first_audio = lambda: setattr(timing, "first_audio", time.perf_counter() - start)
        sentences = SentenceStream()
        parts: list[str] = []
        previous = next((m["content"] for m in reversed(self.history) if m["role"] == "user"), "")
        schemas = self.tools.schemas(user_text, previous) if self.tools is not None else None
        hints = getattr(self.tools, "hints", None)
        hint = hints(user_text) if hints and schemas else ""
        messages = self.messages_for(user_text, hint)
        trace = Trace(
            question=user_text,
            messages=messages,
            tools_offered=[s["function"]["name"] for s in schemas or []],
            timing=timing,
        )
        # Everything the user said recently: tools may only use details (like a city) that came from the user.
        context = " | ".join(
            [m["content"] for m in self.history[-2 * self.history_turns :] if m["role"] == "user"] + [user_text]
        )
        # A question that needs a fact only a tool can give (weather, battery, screen): hold back any
        # answer until the tool has really run, so an invented "22°C" is never spoken. Requests for
        # actions aren't held: "I can't do that yet" is a fine answer without a tool.
        lookup = getattr(self.tools, "needs_lookup", None)
        hold = bool(hint) and (lookup(user_text) if lookup else True)
        used_tool = False
        nudged = False
        claim_nudged = False
        cued = False

        new_round = [False]
        # Text waits here until a sentence is complete; each sentence is checked before it is shown or
        # spoken. A sentence claiming an action ("I've opened Chrome") when no action ran this turn is a
        # false claim: it is dropped, and the rest of that round is suppressed.
        pending = [""]
        false_claim = [False]

        def release(sentence: str) -> None:
            if not sentence or false_claim[0]:
                return
            if not used_tool and CLAIM.search(sentence):
                false_claim[0] = True
                return
            if new_round[0] and parts and not parts[-1][-1:].isspace() and not sentence[:1].isspace():
                sentence = " " + sentence  # a new round's text must not run into the previous sentence
            new_round[0] = False
            parts.append(sentence)
            self.on_text(sentence)
            if voice is not None:
                for spoken in sentences.feed(sentence):
                    voice.say(spoken)

        def emit(text: str) -> None:
            pending[0] += text.replace("*", "")  # markdown emphasis ("*Rage 2*") is never shown or spoken
            *done, pending[0] = _SENTENCE_END.split(pending[0])
            for sentence in done:
                release(sentence + " ")  # keep the space the split removed

        def flush_pending() -> None:
            rest, pending[0] = pending[0], ""
            release(rest)

        limit = MAX_TOOL_ROUNDS  # one more when a skill starts: opening it shouldn't cost one of its steps
        for _round in itertools.count():
            if _round > limit:
                break
            calls: list[ToolCall] = []
            said: list[str] = []
            holding = hold and not used_tool
            new_round[0] = True
            false_claim[0] = False
            for item in self.brain.stream_reply(messages, tools=schemas or None):
                if cancelled():
                    break
                if isinstance(item, ToolCall):
                    calls.append(item)
                    continue
                if timing.first_text is None:
                    timing.first_text = time.perf_counter() - start
                said.append(item)
                if not holding:
                    emit(item)
            text = "".join(said)
            if not calls and not holding:
                flush_pending()  # the round's last sentence (with tool calls, it is checked after they run)
            if cancelled() or self.tools is None:
                if holding:
                    emit(text)
                    flush_pending()
                break
            if not calls and false_claim[0]:
                # It claimed an action that never happened. Make it act for real, or say it can't.
                if not claim_nudged:
                    claim_nudged = True
                    trace.nudges += 1
                    messages.append({"role": "assistant", "content": text})
                    messages.append({"role": "user", "content": CLAIM_NUDGE})
                    continue
                false_claim[0] = False  # the honest fallback must get through
                pending[0] = ""
                emit(CANT_DO)
                flush_pending()
                break
            if not calls:
                if holding and _unverified(text) and not nudged:
                    # An answer with numbers but no tool: drop it, and make the brain check for real.
                    nudged = True
                    trace.nudges += 1
                    messages.append({"role": "assistant", "content": text})
                    messages.append({"role": "user", "content": NUDGE})
                    continue
                if holding and _unverified(text):
                    emit(CANT_CHECK)  # still guessing after a nudge: say so instead of the guess
                    flush_pending()
                    break
                if holding:
                    emit(text)  # e.g. "Which city?" is fine
                    flush_pending()
                    break
                # "Let me check, one moment" with no tool call: make it actually check (once).
                if used_tool or nudged or not schemas or not PROMISE.search(text):
                    break
                nudged = True
                trace.nudges += 1
                messages.append({"role": "assistant", "content": text})
                messages.append({"role": "user", "content": NUDGE})
                continue
            used_tool = True
            flush_pending()  # text said before the tool call (now that an action has run)
            # A slow tool and nothing said yet: a short filler ("One moment, sir.") plays at once, made in
            # advance, so ORION is never silent while it works. Once per reply, never in Quiet mode.
            cue = getattr(voice, "cue", None)
            if cue is not None and not parts and not cued and wants_filler(c.name for c in calls):
                cued = True
                cue(self.fillers.pick())
            # Run each requested tool through the gatekeeper, then let the brain answer with the results.
            messages.append({"role": "assistant", "content": text, "tool_calls": [c.as_message_part() for c in calls]})
            for call in calls:
                result = self.tools.run(call, reason=user_text, context=context)
                messages.append({"role": "tool", "tool_name": call.name, "content": result})
                trace.tool_calls.append((call.name, dict(call.arguments), result))
            override = getattr(self.tools, "schemas_override", None)
            narrowed = override() if callable(override) else None
            if narrowed is not None:
                schemas = narrowed  # a skill is running: only its declared tools from now on
                limit = MAX_TOOL_ROUNDS + 1
            if _round == limit - 1:
                schemas = None  # last round: answer with what we have, no more tools
        flush_pending()
        if voice is not None and not cancelled():
            for sentence in sentences.flush():
                voice.say(sentence)
        reply = strip_thinking("".join(parts)).strip()
        timing.total = time.perf_counter() - start
        self.history += [{"role": "user", "content": user_text}, {"role": "assistant", "content": reply}]
        del self.history[:-MAX_HISTORY_MESSAGES]
        trace.reply = reply
        self.record(trace)
        return reply, timing
