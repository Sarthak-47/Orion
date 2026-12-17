"""The daily briefing: your day in a few spoken sentences, built from real data without the brain.

Said on your first conversation of the day (the day turns over at 4 am), or when you say
"good morning" or "brief me". A part whose source isn't connected says so instead of guessing.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from orion.cards import make_card
from orion.mail.models import Email, Event
from orion.proactive.outdoor import Outdoor
from orion.proactive.timing import DAY_STARTS_AT

ASKED_FOR = re.compile(
    r"^\s*(?:(?:hey|ok|okay)\s+)?(?:orion[,\s]+)?(?:"
    r"good\s+morning|morning|brief\s+me|(?:give\s+me\s+)?(?:my|the|a|today'?s|daily|morning)\s+briefing"
    r"|what'?s\s+(?:on\s+)?(?:for\s+)?today|how\s+does\s+my\s+day\s+look"
    r")(?:[,\s]+(?:orion|sir|please))*\s*[.!?]*\s*$",
    re.IGNORECASE,
)
GREETING = re.compile(
    r"^\s*(?:hi|hello|hey|good\s+(?:afternoon|evening)|yo)(?:[,\s]+(?:orion|there|sir))*\s*[.!?]*\s*$",
    re.IGNORECASE,
)
MAX_NAMES = 3


def asks_for_briefing(text: str) -> bool:
    """'good morning', 'brief me', 'my briefing': the briefing at any time of day."""
    return bool(ASKED_FOR.match(text or ""))


def is_greeting(text: str) -> bool:
    """A plain hello: on the first conversation of the day, the briefing is the answer."""
    return bool(GREETING.match(text or ""))


@dataclass
class DayData:
    """What the briefing is made of; a note says why a part is missing."""

    now: datetime
    outdoor: Outdoor | None = None
    outdoor_note: str = ""
    events: list[Event] = field(default_factory=list)
    events_note: str = ""
    urgent: list[Email] = field(default_factory=list)
    mail_note: str = ""
    reminders: list[tuple[datetime, str]] = field(default_factory=list)
    news: list = field(default_factory=list)  # Headline: other people's words, read out only
    news_note: str = ""


def greeting(now: datetime) -> str:
    if DAY_STARTS_AT <= now.hour < 12:
        return "Good morning, sir."
    if 12 <= now.hour < 17:
        return "Good afternoon, sir."
    if now.hour >= 17:
        return "Good evening, sir."
    return "Hello, sir. Still up, I see."


def _clock(moment: datetime) -> str:
    return f"{moment:%I:%M %p}".lstrip("0").replace(":00 ", " ")


def _names(items: list[str]) -> str:
    items = items[:MAX_NAMES]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def build(day: DayData, mask: Callable[[str], str] = lambda s: s) -> tuple[str, dict]:
    """(what to say, the card). Names and titles are other people's words: masked, and only read out."""
    now = day.now
    said = [greeting(now), f"It's {now:%A}, {now.day} {now:%B}."]
    lines = [f"{now:%A %d %B %Y}"]
    if day.outdoor is not None:
        said.append(day.outdoor.spoken())
        lines += day.outdoor.lines()
    elif day.outdoor_note:
        lines.append(f"Weather: {day.outdoor_note}")

    left = sorted((e for e in day.events if e.end > now), key=lambda e: e.start)
    if day.events_note:
        lines.append(f"Calendar: {day.events_note}")
    elif not left:
        said.append("Your calendar is clear for the rest of today.")
        lines.append("Calendar: nothing more today")
    else:
        first = left[0]
        title = mask(first.title)[:80]
        when = "all day" if first.all_day else f"at {_clock(first.start)}"
        if len(left) == 1:
            said.append(f"You have one thing on your calendar: {title} {when}.")
        else:
            said.append(f"You have {len(left)} things on your calendar, starting with {title} {when}.")
        for e in left[:6]:
            lines.append(f"{'All day' if e.all_day else _clock(e.start)}: {mask(e.title)[:80]}")

    if day.mail_note:
        lines.append(f"Email: {day.mail_note}")
    elif day.urgent:
        senders = list(dict.fromkeys(mask(m.sender)[:40] for m in day.urgent))
        count = "One urgent email" if len(day.urgent) == 1 else f"{len(day.urgent)} urgent emails"
        said.append(f"{count}, from {_names(senders)}.")
        lines += [f"Urgent: {mask(m.sender)[:40]}: {mask(m.subject)[:70]}" for m in day.urgent[:5]]
    else:
        lines.append("Email: nothing urgent")

    if day.news:
        said.append("In the news: " + "; ".join(mask(h.title)[:120] for h in day.news[:2]) + ".")
        lines += [f"News ({h.source}): {mask(h.title)[:110]}" for h in day.news[:6]]
    elif day.news_note:
        lines.append(f"News: {day.news_note}")

    if day.reminders:
        first_at, first_text = day.reminders[0]
        more = f", and {len(day.reminders) - 1} more" if len(day.reminders) > 1 else ""
        said.append(f"A reminder at {_clock(first_at)}: {first_text}{more}.")
        lines += [f"Reminder {_clock(at)}: {text}" for at, text in day.reminders[:5]]

    card = make_card("list", "Your briefing", lines=lines, note="Built from your data, no AI.")
    return " ".join(s for s in said if s), card


def end_of_day(now: datetime) -> datetime:
    """When this day (4 am to 4 am) ends."""
    start = now.replace(hour=DAY_STARTS_AT, minute=0, second=0, microsecond=0)
    if now.hour < DAY_STARTS_AT:
        start -= timedelta(days=1)
    return start + timedelta(days=1)
