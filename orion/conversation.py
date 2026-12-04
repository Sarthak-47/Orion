"""One conversation: history, streaming the brain's reply into the voice, timing.

Kept free of audio and model imports so it can be tested with fakes.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from orion.brain.base import Brain, Message
from orion.brain.persona import script_hint, system_prompt
from orion.speech_text import SentenceStream, strip_thinking


class Voice(Protocol):
    on_first_audio: Callable[[], None] | None

    def say(self, sentence: str) -> None: ...

    def stop(self) -> None: ...


@dataclass
class Timing:
    """Seconds from the end of the user's turn to each milestone."""

    first_text: float | None = None
    first_audio: float | None = None
    total: float | None = None


@dataclass
class Conversation:
    brain: Brain
    voice: Voice | None = None
    name: str = "Orion"
    user_title: str = "sir"
    history_turns: int = 10
    history: list[Message] = field(default_factory=list)
    on_text: Callable[[str], None] = lambda _chunk: None

    def messages_for(self, user_text: str) -> list[Message]:
        recent = self.history[-2 * self.history_turns :]
        return [
            {"role": "system", "content": system_prompt(self.name, self.user_title)},
            *recent,
            # The script reminder goes only to the brain; history keeps the plain question.
            {"role": "user", "content": user_text + "\n\n" + script_hint(user_text)},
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
        voice = self.voice if speak else None
        if voice is not None:
            voice.on_first_audio = lambda: setattr(timing, "first_audio", time.perf_counter() - start)
        sentences = SentenceStream()
        parts: list[str] = []
        for chunk in self.brain.stream_reply(self.messages_for(user_text)):
            if cancelled():
                break
            if timing.first_text is None:
                timing.first_text = time.perf_counter() - start
            parts.append(chunk)
            self.on_text(chunk)
            if voice is not None:
                for sentence in sentences.feed(chunk):
                    voice.say(sentence)
        if voice is not None and not cancelled():
            for sentence in sentences.flush():
                voice.say(sentence)
        reply = strip_thinking("".join(parts)).strip()
        timing.total = time.perf_counter() - start
        self.history += [{"role": "user", "content": user_text}, {"role": "assistant", "content": reply}]
        return reply, timing
