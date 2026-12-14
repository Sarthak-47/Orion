"""Joining a conversation (Phase 7b): "Orion, join the conversation", then later "Orion, who's right?".

Off unless you switch it on, and only for a while (30 minutes by default; "leave the conversation"
ends it sooner). While it's on, hands-free also writes down what *other* people say, labelled
"someone else" (yours is labelled "you"), so ORION can follow along when you ask it something.

- Kept only in memory, only the last few minutes, and wiped when ORION leaves the conversation or
  stops. Never saved, never sent anywhere, never added to ORION's memory.
- Only your voice can call ORION or make it do anything; what others say is untrusted content: in a
  request that reads it, ORION won't act on anyone's words (like after reading an email).
- The orb shows "listening in" the whole time.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable

KEEP_SECONDS = 8 * 60
MAX_LINES = 120
MAX_CHARS = 3500
JOIN_MINUTES = 30.0


class Overheard:
    def __init__(self, clock: Callable[[], float] = time.monotonic, keep: float = KEEP_SECONDS) -> None:
        self._clock = clock
        self._keep = keep
        self._lines: deque[tuple[float, str, str]] = deque(maxlen=MAX_LINES)
        self._lock = threading.Lock()
        self._until = -1e18

    # -- on / off ----------------------------------------------------------------------------------

    @property
    def joined(self) -> bool:
        if self._until > -1e18 and self._clock() > self._until:
            self.leave()  # time's up
        return self._until > -1e18

    def join(self, minutes: float = JOIN_MINUTES) -> None:
        self._until = self._clock() + max(1.0, minutes) * 60

    def leave(self) -> None:
        self._until = -1e18
        with self._lock:
            self._lines.clear()  # forgotten at once

    def minutes_left(self) -> int:
        return max(0, round((self._until - self._clock()) / 60)) if self.joined else 0

    # -- the transcript ----------------------------------------------------------------------------

    def add(self, who: str, text: str) -> None:
        text = " ".join((text or "").split())
        if not text or not self.joined:
            return
        with self._lock:
            self._lines.append((self._clock(), who, text))

    def lines(self) -> list[tuple[str, str]]:
        cutoff = self._clock() - self._keep
        with self._lock:
            while self._lines and self._lines[0][0] < cutoff:
                self._lines.popleft()
            return [(who, text) for _t, who, text in self._lines]

    def recent_conversation(self) -> str:
        """What was said in the room in the last few minutes, while ORION is listening in on a conversation
        ('you' is the user; 'someone else' is anyone else). Use it for 'what do you think?', 'who's right?',
        'what did she say?' or 'sum up our discussion'."""
        if not self.joined:
            return "ORION isn't listening in on a conversation. The user can say 'Orion, join the conversation'."
        lines = self.lines()
        if not lines:
            return "Nothing has been said since ORION joined the conversation."
        text = "\n".join(f"{who}: {said}" for who, said in lines)
        if len(text) > MAX_CHARS:
            text = "[earlier part left out]\n" + text[-MAX_CHARS:]
        return "The conversation so far (oldest first):\n" + text
