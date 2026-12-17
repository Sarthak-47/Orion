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
        self.drafts: list[dict] = []
        self.sent: list[dict] = []  # "sent" emails stay here: the fake inbox can't reach anyone

    def save_draft(self, to: str, subject: str, body: str, reply_to: Email | None = None) -> str:
        draft_id = f"d{len(self.drafts) + 1:02d}"
        self.drafts.append(
            {"id": draft_id, "to": to, "subject": subject, "body": body, "reply_to": reply_to.id if reply_to else ""}
        )
        return draft_id

    def send(self, to: str, subject: str, body: str, reply_to: Email | None = None) -> str:
        from orion.safety.confirm import inside_clicked_card

        if not inside_clicked_card():  # same rule as Gmail: only from a card you clicked
            raise PermissionError("Sending happens only from a confirmation card you click.")
        sent_id = f"s{len(self.sent) + 1:02d}"
        self.sent.append(
            {"id": sent_id, "to": to, "subject": subject, "body": body, "reply_to": reply_to.id if reply_to else ""}
        )
        return sent_id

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
                thread_id=f"thread-{e['id']}",
                message_id=f"<{e['id']}@fake-inbox.example>",
            )
            for e in self._raw
        ]
        out.sort(key=lambda m: m.when, reverse=True)
        return out[:limit]


class FakeCalendar:
    name = "fake calendar"

    def __init__(self, path: Path = FAKE_DATA, clock: Callable[[], datetime] = _now) -> None:
        self._raw = _load(path)["events"]
        self.responses: dict[str, str] = {}  # replies to invites (event id -> accepted / declined / tentative)
        self._clock = clock
        self.added: list[Event] = []

    def add_event(self, title: str, start: datetime, end: datetime, location: str = "") -> Event:
        event = Event(
            id=f"new{len(self.added) + 1:02d}", title=title, start=start, end=end, location=location, tentative=True
        )
        self.added.append(event)
        return event

    def invite(self, title: str, start: datetime, end: datetime, guests: list[str], location: str = "") -> Event:
        event = Event(
            id=f"inv{len(self.added) + 1:02d}", title=title, start=start, end=end, location=location,
            attendees=tuple(guests),
        )  # fmt: skip
        self.added.append(event)
        return event

    def respond(self, event_id: str, answer: str) -> None:
        self.responses[event_id] = answer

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
                        invited_by=e.get("invited_by", ""),
                    )
                )
        out.extend(ev for ev in self.added if ev.start < end and ev.end > start)
        return sorted(out, key=lambda ev: ev.start)
