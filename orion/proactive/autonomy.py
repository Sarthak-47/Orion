"""The autonomy core: decides whether a notice from the cores is worth saying now.

- Your requests always come first: nothing is said while you're talking to ORION.
- During a game, a film, a call or Quiet mode, notices wait; an urgent one (a meeting starting now)
  is shown on a silent card instead.
- During quiet hours, notices wait too (urgent ones still get the silent card).
- Never more than one spoken notice per GAP seconds; waiting notices are said together.
- A notice that has gone stale (the meeting began long ago) is dropped, not said late.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from orion.proactive.cores import Notice
from orion.proactive.timing import GoodTiming

GAP = 90.0
MAX_TOGETHER = 3
MAX_WAITING = 30


class Autonomy:
    def __init__(
        self,
        timing: GoodTiming,
        speak: Callable[[str], None],
        show_card: Callable[[dict], None] = lambda _c: None,
        note: Callable[[str], None] = lambda _n: None,
        record: Callable[..., None] = lambda *_a, **_k: None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.timing = timing
        self.speak = speak
        self.show_card = show_card
        self.note = note
        self.record = record  # the audit log
        self.clock = clock
        self._lock = threading.Lock()
        self._waiting: list[Notice] = []
        self._keys: set[str] = set()
        self._spoke_at = -1e18

    def post(self, notice: Notice) -> None:
        with self._lock:
            if notice.key in self._keys:
                return
            self._keys.add(notice.key)
            self._waiting = (self._waiting + [notice])[-MAX_WAITING:]

    @property
    def waiting(self) -> list[Notice]:
        with self._lock:
            return list(self._waiting)

    def tick(self) -> None:
        now = self.clock()
        with self._lock:
            stale = [n for n in self._waiting if n.expires <= now]
            self._waiting = [n for n in self._waiting if n.expires > now]
        for n in stale:
            self.record("notice", key=n.key.split(":", 1)[0], outcome="dropped: stale")
        if not self._waiting:
            return
        reason = self.timing.wait_reason()
        if reason:
            with self._lock:
                urgent = [n for n in self._waiting if n.urgent(now)]
                self._waiting = [n for n in self._waiting if not n.urgent(now)]
            for n in urgent:  # silent: a card and the orb's pill, no voice
                self.show_card(n.card or _card_for(n.say(now)))
                self.note("on screen: " + n.key.split(":", 1)[0])
                self.record("notice", key=n.key.split(":", 1)[0], outcome=f"card only: {reason}")
            return
        if now - self._spoke_at < GAP:
            return
        with self._lock:
            now_due, self._waiting = self._waiting[:MAX_TOGETHER], self._waiting[MAX_TOGETHER:]
        self._spoke_at = now
        self.speak(" ".join(n.say(now) for n in now_due))
        for n in now_due:
            if n.card is not None:
                self.show_card(n.card)
            self.record("notice", key=n.key.split(":", 1)[0], outcome="said")


def _card_for(text: str) -> dict:
    from orion.cards import make_card

    return make_card("text", "ORION", lines=[text])
