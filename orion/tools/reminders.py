"""Reminders and timers (Tier 1: local, and you can cancel them).

Saved to data/reminders.json (on this PC only), so they survive a restart. A background thread
checks every second; when one is due ORION says it and shows it on the orb. Any that came due while
ORION was off are mentioned the next time it starts.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

from orion.paths import DATA

REMINDERS_FILE = DATA / "reminders.json"
MAX_REMINDERS = 50
MAX_MINUTES = 60 * 24 * 30  # 30 days


@dataclass
class Reminder:
    id: int
    text: str
    due: float  # epoch seconds
    kind: str = "reminder"  # or "timer", or "job" (a request ORION runs on its own then)
    repeat: str = ""  # "", "daily", "weekdays", "weekends", "weekly", or "every:<minutes>"

    def when(self, now: float) -> str:
        due = datetime.fromtimestamp(self.due)
        left = self.due - now
        if left < 3600:
            text = f"in {max(1, round(left / 60))} min ({due:%I:%M %p})"
        else:
            day = "today" if due.date() == datetime.fromtimestamp(now).date() else f"{due:%a %d %b}"
            text = f"{day} at {due:%I:%M %p}"
        return text + (f", repeating {describe_repeat(self.repeat)}" if self.repeat else "")


MIN_REPEAT_MINUTES = 5


def parse_repeat(text: str) -> str | None:
    """'every day', 'weekdays', 'every 2 hours' ... -> a stored form; '' for no repeat; None if not understood."""
    t = text.strip().lower()
    if t in ("", "no", "none", "once", "never"):
        return ""
    if t in ("daily", "every day", "everyday", "each day"):
        return "daily"
    if t in ("weekdays", "every weekday", "on weekdays", "monday to friday", "mon-fri"):
        return "weekdays"
    if t in ("weekends", "every weekend", "on weekends"):
        return "weekends"
    if t in ("weekly", "every week", "once a week"):
        return "weekly"
    m = re.fullmatch(r"(?:every\s+)?(?:(\d+(?:\.\d+)?|an?|one|half\s+an?)\s*)?(minutes?|mins?|hours?|hrs?|hourly)", t)
    if m:
        word = m.group(1) or "1"  # "every hour" = every 1 hour
        amount = {"a": 1.0, "an": 1.0, "one": 1.0}.get(word)
        if amount is None:
            amount = 0.5 if word.startswith("half") else float(word)
        minutes = amount * (60 if m.group(2).startswith("h") else 1)
        return f"every:{minutes:g}" if minutes >= MIN_REPEAT_MINUTES else None
    return None


def describe_repeat(repeat: str) -> str:
    if repeat.startswith("every:"):
        minutes = float(repeat.split(":", 1)[1])
        return f"every {minutes / 60:g} hours" if minutes >= 60 else f"every {minutes:g} minutes"
    return {"daily": "every day", "weekdays": "on weekdays", "weekends": "on weekends", "weekly": "every week"}.get(
        repeat, repeat
    )


def next_due(due: float, repeat: str, now: float) -> float | None:
    """The next time a repeating reminder is due after `now` (skipping any missed while ORION was off)."""
    if not repeat:
        return None
    if repeat.startswith("every:"):
        step = float(repeat.split(":", 1)[1]) * 60
        missed = max(0, int((now - due) // step) + 1)
        return due + missed * step
    when = datetime.fromtimestamp(due)
    while when.timestamp() <= now:
        when += timedelta(days=7 if repeat == "weekly" else 1)
        if repeat == "weekdays":
            while when.weekday() >= 5:
                when += timedelta(days=1)
        elif repeat == "weekends":
            while when.weekday() < 5:
                when += timedelta(days=1)
    return when.timestamp()


def parse_clock(text: str, now: datetime) -> datetime | None:
    """'18:30', '6:30 pm', '6pm', '7 am' -> the next time it is that o'clock (today, or tomorrow if passed)."""
    m = re.fullmatch(r"\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?\s*", text.lower())
    if not m:
        return None
    hour, minute, half = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").replace(".", "")
    if half == "pm" and hour < 12:
        hour += 12
    if half == "am" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        return None
    due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if due <= now:
        due += timedelta(days=1)
    return due


class Reminders:
    def __init__(
        self,
        path: Path = REMINDERS_FILE,
        clock: Callable[[], float] = time.time,
        on_due: Callable[[Reminder, bool], None] = lambda _r, _late: None,
    ) -> None:
        self.path = path
        self.clock = clock
        self.on_due = on_due  # (reminder, missed_while_off)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._items: list[Reminder] = self._load()

    # -- storage ---------------------------------------------------------------------

    def _load(self) -> list[Reminder]:
        try:
            return [Reminder(**r) for r in json.loads(self.path.read_text(encoding="utf-8"))]
        except (FileNotFoundError, ValueError, TypeError):
            return []

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps([asdict(r) for r in self._items], indent=1), encoding="utf-8")

    def _add(self, text: str, due: float, kind: str, repeat: str = "") -> Reminder:
        with self._lock:
            if len(self._items) >= MAX_REMINDERS:
                raise ValueError("There are already 50 reminders; cancel some first.")
            rid = max((r.id for r in self._items), default=0) + 1
            item = Reminder(rid, text.strip()[:200], due, kind, repeat)
            self._items.append(item)
            self._save()
            return item

    # -- the tools -----------------------------------------------------------------

    def set_timer(self, minutes: float, label: str = "") -> str:
        """Start a countdown timer, e.g. 10 minutes for tea."""
        minutes = float(minutes)
        if not 0 < minutes <= MAX_MINUTES:
            return "A timer must be between a few seconds and 30 days."
        item = self._add(label or "Timer", self.clock() + minutes * 60, "timer")
        return f"Timer {item.id} set: {label or 'timer'}, {item.when(self.clock())}."

    def set_reminder(self, what: str, at_time: str = "", minutes_from_now: float = 0, repeat: str = "") -> str:
        """Remind the user at a clock time ('18:30', '6 pm') or in N minutes; optionally repeating
        ('every day', 'weekdays', 'weekends', 'weekly', 'every 2 hours')."""
        if not what.strip():
            return "What should the reminder say? Ask the user."
        return self._schedule(what, at_time, minutes_from_now, repeat, "reminder")

    def schedule_job(self, request: str, at_time: str = "", repeat: str = "", minutes_from_now: float = 0) -> str:
        """Run a request later on its own and tell the user what it found, e.g. 'check my urgent emails'
        every weekday at 8. A job only looks things up (mail, calendar, weather, reminders); it never acts."""
        if not request.strip():
            return "What should the job check? Ask the user."
        done = self._schedule(request, at_time, minutes_from_now, repeat, "job")
        if not done.startswith("Job"):
            return done
        return done + " It only looks things up and tells you; it never acts."

    def _schedule(self, what: str, at_time: str, minutes_from_now: float, repeat: str, kind: str) -> str:
        repeat_code = parse_repeat(repeat)
        if repeat_code is None:
            return (
                f"Couldn't understand the repeat {repeat!r}. Use 'every day', 'weekdays', 'weekends', 'weekly' "
                f"or 'every N minutes/hours' (at least {MIN_REPEAT_MINUTES} minutes)."
            )
        now = self.clock()
        if at_time:
            due = parse_clock(at_time, datetime.fromtimestamp(now))
            if due is None:
                return f"Couldn't understand the time {at_time!r}. Use a time like '18:30' or '6 pm'."
            due_ts = due.timestamp()
        elif minutes_from_now and 0 < float(minutes_from_now) <= MAX_MINUTES:
            due_ts = now + float(minutes_from_now) * 60
        elif repeat_code.startswith("every:"):
            due_ts = now + float(repeat_code.split(":", 1)[1]) * 60  # "every 2 hours" starts in 2 hours
        else:
            return "When should I remind the user? Ask for a time or how many minutes from now."
        if repeat_code in ("weekdays", "weekends"):
            first = datetime.fromtimestamp(due_ts)  # move to the first matching day, if needed
            while (first.weekday() >= 5) == (repeat_code == "weekdays"):
                first += timedelta(days=1)
            due_ts = first.timestamp()
        item = self._add(what, due_ts, kind, repeat_code)
        return f"{kind.capitalize()} {item.id} set: {item.text}, {item.when(now)}."

    def list_reminders(self) -> str:
        """List the reminders and timers that are still waiting."""
        now = self.clock()
        with self._lock:
            items = sorted(self._items, key=lambda r: r.due)
        if not items:
            return "No reminders or timers are set."
        return "Waiting: " + "; ".join(f"{r.id}. {r.text} ({r.kind}), {r.when(now)}" for r in items) + "."

    def cancel_reminder(self, which: str) -> str:
        """Cancel a reminder or timer by its number or by words from it ('tea', 'call mom', or 'all')."""
        which = str(which).strip().lower()
        with self._lock:
            if which in ("all", "everything"):
                gone, self._items = self._items, []
            else:
                gone = [r for r in self._items if which == str(r.id) or (which and which in r.text.lower())]
                self._items = [r for r in self._items if r not in gone]
            self._save()
        if not gone:
            return f"No reminder matches {which!r}."
        return "Cancelled: " + ", ".join(f"{r.text} ({r.kind})" for r in gone) + "."

    def upcoming(self, until: float, kind: str = "") -> list[Reminder]:
        """What is due from now until `until` (epoch seconds), soonest first; optionally of one kind."""
        now = self.clock()
        with self._lock:
            items = [r for r in self._items if now <= r.due <= until and (not kind or r.kind == kind)]
        return sorted(items, key=lambda r: r.due)

    # -- running ---------------------------------------------------------------------

    def check_due(self, missed: bool = False) -> list[Reminder]:
        now = self.clock()
        with self._lock:
            due = [r for r in self._items if r.due <= now]
            if due:
                keep = [r for r in self._items if r.due > now]
                for r in due:  # repeating ones come back for their next time
                    upcoming = next_due(r.due, r.repeat, now)
                    if upcoming is not None:
                        keep.append(Reminder(r.id, r.text, upcoming, r.kind, r.repeat))
                self._items = keep
                self._save()
        for r in sorted(due, key=lambda r: r.due):
            self.on_due(r, missed)
        return due

    def start(self) -> None:
        """Announce reminders missed while ORION was off, then check every second."""
        self.check_due(missed=True)

        def loop() -> None:
            while not self._stop.wait(1.0):
                self.check_due()

        threading.Thread(target=loop, daemon=True, name="reminders").start()

    def stop(self) -> None:
        self._stop.set()


def announcement(r: Reminder, missed: bool) -> str:
    if missed:
        return f"While I was off, sir, you had a {r.kind} at {datetime.fromtimestamp(r.due):%I:%M %p}: {r.text}."
    if r.kind == "timer":
        return f"Sir, your {r.text.lower() if r.text != 'Timer' else 'timer'} is done."
    return f"Reminder, sir: {r.text}."
