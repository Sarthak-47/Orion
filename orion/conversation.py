"""One conversation: history, streaming the brain's reply into the voice, timing.

Kept free of audio and model imports so it can be tested with fakes.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from orion.brain.base import Brain, Message, ToolCall
from orion.brain.persona import system_prompt, turn_hint
from orion.speech_text import SentenceStream, strip_thinking
from orion.tools.router import PROMISE


class Voice(Protocol):
    on_first_audio: Callable[[], None] | None

    def say(self, sentence: str) -> None: ...

    def stop(self) -> None: ...


class ToolHost(Protocol):
    """What the conversation needs to use tools; the app implements it with the gatekeeper."""

    def schemas(self, *texts: str) -> list[dict]: ...

    def run(self, call: ToolCall, reason: str, context: str = "") -> str: ...


MAX_TOOL_ROUNDS = 3  # tool calls per question, so a confused model can't loop
NUDGE = "(You answered without calling a tool. Call the right tool now, then answer briefly from its result.)"
CANT_CHECK = "Sorry, I couldn't check that properly just now."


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

    def record(self, trace: Trace) -> None:
        self.last_trace = trace
        self.on_trace(trace)

    def messages_for(self, user_text: str, tool_hint: str = "") -> list[Message]:
        recent = self.history[-2 * self.history_turns :]
        # Reminders go only to the brain; history keeps the plain question.
        reminders = (f"({tool_hint})\n" if tool_hint else "") + turn_hint(user_text)
        return [
            {"role": "system", "content": system_prompt()},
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
        # A question that needs a tool: hold back any answer with numbers until the tool has really run,
        # so an invented "22°C" is never spoken.
        hold = bool(hint)
        used_tool = False
        nudged = False

        new_round = [False]

        def emit(text: str) -> None:
            text = text.replace("*", "")  # markdown emphasis ("*Rage 2*") is never shown or spoken
            if not text:
                return
            if new_round[0] and parts and not parts[-1][-1:].isspace() and not text[:1].isspace():
                text = " " + text  # a new round's text must not run into the previous sentence
            new_round[0] = False
            parts.append(text)
            self.on_text(text)
            if voice is not None:
                for sentence in sentences.feed(text):
                    voice.say(sentence)

        for _round in range(MAX_TOOL_ROUNDS + 1):
            calls: list[ToolCall] = []
            said: list[str] = []
            holding = hold and not used_tool
            new_round[0] = True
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
            if cancelled() or self.tools is None:
                if holding:
                    emit(text)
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
                    break
                if holding:
                    emit(text)  # e.g. "Which city?" is fine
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
            # Run each requested tool through the gatekeeper, then let the brain answer with the results.
            messages.append({"role": "assistant", "content": text, "tool_calls": [c.as_message_part() for c in calls]})
            for call in calls:
                result = self.tools.run(call, reason=user_text, context=context)
                messages.append({"role": "tool", "tool_name": call.name, "content": result})
                trace.tool_calls.append((call.name, dict(call.arguments), result))
            if _round == MAX_TOOL_ROUNDS - 1:
                schemas = None  # last round: answer with what we have, no more tools
        if voice is not None and not cancelled():
            for sentence in sentences.flush():
                voice.say(sentence)
        reply = strip_thinking("".join(parts)).strip()
        timing.total = time.perf_counter() - start
        self.history += [{"role": "user", "content": user_text}, {"role": "assistant", "content": reply}]
        trace.reply = reply
        self.record(trace)
        return reply, timing
