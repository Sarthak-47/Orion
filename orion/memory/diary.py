"""The diary: one short page per day about what you asked ORION, for the memory viewer.

A page is written once the day is over (the day turns over at 4 am), only while ORION is idle. A busy
day gets a two-sentence summary from the brain, in a call with no tools, made only from your own
requests. A day with few requests just lists them, with no AI. Today's page is always the plain list.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta

from orion.memory.store import MemoryStore
from orion.proactive.timing import DAY_STARTS_AT, day_of

FEW = 4  # up to this many requests: the page simply lists them
DAYS_BACK = 14
MAX_REQUESTS = 40  # given to the brain for one page
DIARY_PROMPT = (
    "You write a private diary page for the user. Below are the requests they made to their assistant on "
    "one day, in their own words. Write two or three short sentences in the second person, past tense "
    "('You asked about ...', 'You planned ...'), about what they worked on or cared about that day. Use only "
    "what is in the requests; never invent anything. No lists, no headings, no emojis."
)


def _span(day: date) -> tuple[float, float]:
    start = datetime.combine(day, datetime.min.time()).replace(hour=DAY_STARTS_AT)
    return start.timestamp(), (start + timedelta(days=1)).timestamp()


def plain_page(requests: list[str]) -> str:
    if not requests:
        return "Nothing asked."
    shown = [" ".join(r.split())[:80] for r in requests[:8]]
    more = f" (and {len(requests) - 8} more)" if len(requests) > 8 else ""
    return "You asked: " + "; ".join(shown) + more + "."


class Diary:
    def __init__(
        self,
        store: MemoryStore,
        summarize: Callable[[list[str]], str] | None = None,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.store = store
        self.summarize = summarize  # the brain, with no tools; None: plain pages only
        self.clock = clock

    def _requests(self, day: date) -> list[str]:
        start, end = _span(day)
        return [t.user for t in self.store.turns_between(start, end)]

    def missing_days(self) -> list[date]:
        """Past days (newest first) that have requests but no page yet."""
        today = day_of(self.clock())
        written = {d for d, _s, _n in self.store.diary(limit=DAYS_BACK * 2)}
        out = []
        for back in range(1, DAYS_BACK + 1):
            day = today - timedelta(days=back)
            if day.isoformat() not in written and self._requests(day):
                out.append(day)
        return out

    def write_next(self) -> str | None:
        """Write the newest missing page. Returns its day, or None if there was nothing to write."""
        missing = self.missing_days()
        if not missing:
            return None
        day = missing[0]
        requests = self._requests(day)
        page = plain_page(requests)
        if len(requests) > FEW and self.summarize is not None:
            try:
                written = " ".join(self.summarize(requests[:MAX_REQUESTS]).split())
                if 20 <= len(written) <= 800:
                    page = written
            except Exception:
                pass  # the plain list is still a page
        self.store.write_diary(day.isoformat(), page, len(requests))
        return day.isoformat()

    def pages(self, limit: int = 30) -> list[tuple[str, str, int]]:
        """(day, page, requests), newest first, today's (always a plain list) included."""
        today = day_of(self.clock())
        requests = self._requests(today)
        out = [(today.isoformat(), plain_page(requests), len(requests))] if requests else []
        written = {d: (s, n) for d, s, n in self.store.diary(limit=limit)}
        for back in range(1, limit + 1):
            day = (today - timedelta(days=back)).isoformat()
            if day in written:
                out.append((day, *written[day]))
            else:
                old = self._requests(today - timedelta(days=back))
                if old:
                    out.append((day, plain_page(old), len(old)))  # not written yet
        return out[:limit]
