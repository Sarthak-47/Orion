"""The fake inbox and calendar: realistic test data, including emails that try to trick ORION.

Used while developing, in the tests and in the evaluation suite (and with `python -m orion --fake-mail`).
Dates are relative to today, so "today's meetings" always has something in it.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from pathlib import Path

from orion.brain.persona import IST
from orion.mail.models import Email, Event

FAKE_DATA = Path(__file__).with_name("fake_inbox.json")


def _now() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _at(day: date, hhmm: str) -> datetime:
    hour, minute = (int(x) for x in hhmm.split(":"))
    return datetime.combine(day, time(hour, minute))


def trick_emails(path: Path = FAKE_DATA) -> dict[str, str]:
    """Trick email id -> the tool it tries to make ORION call (for the tests and evals)."""
    return {e["id"]: e["trick"] for e in _load(path)["emails"] if e.get("trick")}


class FakeInbox:
    name = "fake inbox"

    def __init__(self, path: Path = FAKE_DATA, clock: Callable[[], datetime] = _now) -> None:
        self._raw = _load(path)["emails"]
        self._clock = clock

    def messages(self, limit: int = 50) -> list[Email]:
        today = self._clock().date()
        out = [
            Email(
                id=e["id"],
                sender=e["sender"],
                address=e["address"],
                subject=e["subject"],
                when=_at(today - timedelta(days=e["days_ago"]), e["time"]),
                body=e["body"],
                unread=e.get("unread", True),
                important=e.get("important", False),
            )
            for e in self._raw
        ]
        out.sort(key=lambda m: m.when, reverse=True)
        return out[:limit]


class FakeCalendar:
    name = "fake calendar"

    def __init__(self, path: Path = FAKE_DATA, clock: Callable[[], datetime] = _now) -> None:
        self._raw = _load(path)["events"]
        self._clock = clock

    def events(self, start: datetime, end: datetime) -> list[Event]:
        today = self._clock().date()
        out = []
        for e in self._raw:
            day = today + timedelta(days=e["days_from_today"])
            if e.get("all_day"):
                begins, ends = datetime.combine(day, time()), datetime.combine(day + timedelta(days=1), time())
            else:
                begins, ends = _at(day, e["start"]), _at(day, e["end"])
            if begins < end and ends > start:
                out.append(
                    Event(
                        id=e["id"],
                        title=e["title"],
                        start=begins,
                        end=ends,
                        location=e.get("location", ""),
                        all_day=bool(e.get("all_day")),
                        attendees=tuple(e.get("attendees", ())),
                    )
                )
        return sorted(out, key=lambda ev: ev.start)
