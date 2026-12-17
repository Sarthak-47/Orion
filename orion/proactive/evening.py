"""The end-of-day summary: your day wrapped up in a few spoken sentences, from real data, without the brain.

Said once in the evening (at `[proactive] evening_summary`, when the moment is right and you've used ORION
today), or whenever you say "how was my day" / "wrap up my day". Like the briefing, a part whose source
isn't connected is left out or says so; nothing is guessed.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from orion.cards import make_card
from orion.mail.models import Email, Event

ASKED_FOR = re.compile(
    r"^\s*(?:(?:hey|ok|okay)\s+)?(?:orion[,\s]+)?(?:"
    r"how\s+(?:was|did)\s+my\s+day(?:\s+go)?"
    r"|wrap\s+up\s+(?:my|the)\s+day|(?:give\s+me\s+)?(?:my|an?|the|today'?s)\s+(?:end[\s-]+of[\s-]+(?:the[\s-]+)?day|"
    r"evening|daily)\s+(?:summary|wrap[\s-]?up|recap)|(?:summary|recap)\s+of\s+(?:my|the)\s+day|sum\s+up\s+my\s+day"
    r"|what\s+did\s+i\s+do\s+today|end\s+of\s+(?:the\s+)?day\s+(?:summary|recap)"
    r")(?:[,\s]+(?:orion|sir|please))*\s*[.!?]*\s*$",
    re.IGNORECASE,
)
MAX_SHOWN = 5


def asks_for_summary(text: str) -> bool:
    """'how was my day', 'wrap up my day', 'end of day summary': the summary at any time."""
    return bool(ASKED_FOR.match(text or ""))


def at_time(value: str) -> tuple[int, int] | None:
    """'21:00' -> (21, 0); '' or nonsense -> None (the evening summary is off)."""
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", value or "")
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        return None
    return int(m[1]), int(m[2])


@dataclass
class EveningData:
    now: datetime
    requests: list[str] = field(default_factory=list)  # your own words today (none: memory is off or empty)
    done_events: list[Event] = field(default_factory=list)
    tomorrow: list[Event] = field(default_factory=list)
    calendar_note: str = ""
    urgent: list[Email] = field(default_factory=list)
    mail_note: str = ""
    reminders: list[tuple[datetime, str]] = field(default_factory=list)  # still to come tonight / tomorrow


def _clock(moment: datetime) -> str:
    return f"{moment:%I:%M %p}".lstrip("0").replace(":00 ", " ")


def _short(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def build_summary(day: EveningData, mask: Callable[[str], str] = lambda s: s) -> tuple[str, dict]:
    """(what to say, the card). Event titles, senders and subjects are other people's words: masked, read out."""
    said = ["Here's your day, sir."]
    lines = [f"{day.now:%A %d %B}"]

    n = len(day.requests)
    if n:
        said.append(f"You asked me {'one thing' if n == 1 else f'{n} things'} today.")
        lines.append(f"Requests: {n}")
        lines += [f"  {_short(r, 70)}" for r in day.requests[-3:]]
    if day.calendar_note:
        lines.append(f"Calendar: {day.calendar_note}")
    else:
        if day.done_events:
            k = len(day.done_events)
            said.append(f"{'One thing' if k == 1 else f'{k} things'} on your calendar today.")
            lines.append(f"Today: {k} on the calendar")
        timed = [e for e in day.tomorrow if not e.all_day]
        if day.tomorrow:
            first = (timed or day.tomorrow)[0]
            when = f"at {_clock(first.start)}" if not first.all_day else "all day"
            title = mask(first.title)[:80]
            more = f", {len(day.tomorrow)} things in all" if len(day.tomorrow) > 1 else ""
            said.append(f"Tomorrow starts with {title} {when}{more}.")
            for e in day.tomorrow[:MAX_SHOWN]:
                lines.append(f"Tomorrow {'all day' if e.all_day else _clock(e.start)}: {mask(e.title)[:70]}")
        else:
            said.append("Your calendar is clear tomorrow.")
            lines.append("Tomorrow: nothing on the calendar")
    if day.mail_note:
        lines.append(f"Email: {day.mail_note}")
    elif day.urgent:
        count = "One urgent email is" if len(day.urgent) == 1 else f"{len(day.urgent)} urgent emails are"
        said.append(f"{count} still unread.")
        lines += [f"Unread: {mask(m.sender)[:40]}: {mask(m.subject)[:60]}" for m in day.urgent[:MAX_SHOWN]]
    if day.reminders:
        at, text = day.reminders[0]
        when = _clock(at) if at.date() == day.now.date() else f"tomorrow at {_clock(at)}"
        more = f", and {len(day.reminders) - 1} more" if len(day.reminders) > 1 else ""
        said.append(f"Next reminder {when}: {text}{more}.")
        lines += [f"Reminder {_clock(a)}: {t}" for a, t in day.reminders[:MAX_SHOWN]]
    if len(said) == 1:
        said.append("A quiet day: nothing to report.")
    card = make_card("list", "Your day", lines=lines, note="Built from your data, no AI.")
    return " ".join(said), card
