"""Background cores: small watchers that notice things and post a notice. They never act, and they
never call the brain. The autonomy core (autonomy.py) decides when a notice is worth saying.

- CalendarCore: "Sir, DBMS lecture starts in 10 minutes."
- InboxCore: a new urgent email, or one from a sender you watch for (your professor, a recruiter).
- BreakCore: "You've been at it for 3 hours."
- BatteryCore: the battery is running low.

Mail and calendar from Google are only checked while the internet switch is on: a core never asks.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from orion.cards import make_card
from orion.mail.service import is_suspicious, is_urgent

URGENT_SECONDS = 120  # a meeting this close is urgent: shown on a silent card even during a game or call


@dataclass
class Notice:
    key: str  # one per thing, so it is said once
    text: str | Callable[[float], str]  # what to say; a function gets the time it is said (for "in 3 minutes")
    expires: float = float("inf")  # epoch seconds; after this it isn't worth saying any more
    urgent_from: float = float("inf")  # from this time on, it is urgent
    card: dict | None = None
    posted: float = field(default_factory=time.time)

    def say(self, now: float) -> str:
        return self.text(now) if callable(self.text) else self.text

    def urgent(self, now: float) -> bool:
        return now >= self.urgent_from


class Core:
    name = "core"
    interval = 60.0  # seconds between checks

    def check(self, now: float) -> list[Notice]:  # noqa: ARG002 - every core overrides it
        return []


class CalendarCore(Core):
    name = "calendar"
    interval = 30.0
    REFRESH = 300.0  # read the calendar every 5 minutes; check the times every 30 s

    def __init__(
        self, calendar, may_read: Callable[[], bool], alert_minutes: int = 10, mask=lambda s: s, clock=datetime.now
    ) -> None:
        self.calendar = calendar
        self.may_read = may_read
        self.alert = alert_minutes * 60
        self.mask = mask
        self.clock = clock
        self._events: list = []
        self._read_at = -1e18
        self._told: set[str] = set()

    def check(self, now: float) -> list[Notice]:
        if now - self._read_at >= self.REFRESH and self.may_read():
            start = self.clock()
            try:
                self._events = self.calendar.source.events(start, start + timedelta(hours=2))
                self._read_at = now
            except Exception:
                self._read_at = now - self.REFRESH + 60  # try again in a minute
        out = []
        for ev in self._events:
            if ev.all_day:
                continue
            starts = ev.start.timestamp()
            key = f"event:{ev.id}:{starts}"
            if key in self._told or not 0 < starts - now <= self.alert + self.interval:
                continue
            self._told.add(key)
            title = self.mask(ev.title)[:80]

            def text(at: float, title=title, starts=starts) -> str:
                minutes = round((starts - at) / 60)
                if minutes <= 0:
                    return f"Sir, {title} is starting now."
                return f"Sir, {title} starts in {minutes} minute{'s' if minutes != 1 else ''}."

            when = f"{ev.start:%I:%M %p}".lstrip("0")
            out.append(
                Notice(
                    key,
                    text,
                    expires=starts + 300,
                    urgent_from=starts - URGENT_SECONDS,
                    card=make_card(
                        "list", "Coming up", lines=[f"{when}: {title}"] + ([ev.location] if ev.location else [])
                    ),
                )
            )
        return out


class InboxCore(Core):
    name = "inbox"
    interval = 300.0

    def __init__(self, mail, may_read: Callable[[], bool], watch: list[str] = (), mask=lambda s: s) -> None:
        self.mail = mail
        self.may_read = may_read
        self.watch = [w.strip().lower() for w in watch if w.strip()]
        self.mask = mask
        self._seen: set[str] | None = None  # None until the first look: what's already there isn't news

    def _watched(self, email) -> bool:
        who = f"{email.sender} {email.address}".lower()
        return any(w in who for w in self.watch)

    def check(self, now: float) -> list[Notice]:
        if not self.may_read():
            return []
        try:
            emails = [m for m in self.mail.source.messages() if m.unread]
        except Exception:
            return []
        if self._seen is None:
            self._seen = {m.id for m in emails}
            return []
        out = []
        for m in emails:
            if m.id in self._seen:
                continue
            self._seen.add(m.id)
            if is_suspicious(m) or not (self._watched(m) or is_urgent(m)):
                continue
            sender, subject = self.mask(m.sender)[:40], self.mask(m.subject)[:80]
            out.append(
                Notice(
                    f"email:{m.id}",
                    f"Sir, a new email from {sender}: {subject}.",
                    expires=now + 3 * 3600,
                    card=make_card("list", "New email", lines=[f"{sender}: {subject}"], note="Not opened or read."),
                )
            )
        return out


class BreakCore(Core):
    name = "break"
    interval = 60.0
    AWAY = 600.0  # 10 minutes without touching the PC counts as a break

    def __init__(self, after_hours: float, idle: Callable[[], float]) -> None:
        self.after = after_hours * 3600
        self.idle = idle
        self._since: float | None = None

    def check(self, now: float) -> list[Notice]:
        if self.after <= 0:
            return []
        idle = self.idle()
        if idle >= self.AWAY:
            self._since = None
            return []
        if self._since is None:
            self._since = now - idle
        if now - self._since < self.after:
            return []
        hours = round((now - self._since) / 3600)
        self._since = now  # and again after another stretch
        return [
            Notice(
                f"break:{int(now)}",
                f"Sir, you've been at it for {hours} hour{'s' if hours != 1 else ''}. A short break might help.",
                expires=now + 1800,
            )
        ]


class BatteryCore(Core):
    name = "battery"
    interval = 60.0
    LOW, VERY_LOW = 15, 7

    def __init__(self, read: Callable[[], object | None]) -> None:
        self.read = read
        self._told = False

    def check(self, now: float) -> list[Notice]:
        battery = self.read()
        if battery is None or battery.power_plugged:
            self._told = False
            return []
        if battery.percent > self.LOW or self._told:
            return []
        self._told = True
        percent = round(battery.percent)
        return [
            Notice(
                f"battery:{int(now)}",
                f"Sir, the battery is at {percent} percent. You may want to plug in.",
                expires=now + 900,
                urgent_from=now if percent <= self.VERY_LOW else float("inf"),
                card=make_card("text", "Battery low", lines=[f"{percent}% and not charging"]),
            )
        ]
