"""Exact-shape commands that run instantly, without the brain: apps, media keys, timers.

Unlike the meaning-based fast path (volume), these are matched by fixed patterns: they act, so they
should be predictable. Anything that doesn't fit a pattern exactly goes to the brain. They still go
through the gatekeeper like every other action (and need your voice once you've enrolled).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

_POLITE = r"(?:(?:hey\s+)?orion[,!]?\s+)?(?:please\s+|can you\s+|could you\s+)?"
_END = r"(?:\s+please)?[.!?]?\s*$"

_APP = re.compile(rf"^{_POLITE}(open|launch|start|close|quit|exit|switch to|go to)\s+(?:the\s+)?(.+?){_END}", re.I)
_PLAY_PAUSE = re.compile(
    # Not "stop": that usually means "stop talking", and the play/pause key would start music if none plays.
    rf"^{_POLITE}(pause|resume|unpause|play)(?:\s+(?:the\s+)?(?:music|song|video|it|playback|track))?{_END}",
    re.I,
)
_NEXT = re.compile(rf"^{_POLITE}(?:next|skip)(?:\s+(?:this\s+|the\s+)?(?:song|track|video|one))?{_END}", re.I)
# Not a bare "go back": too common in conversation.
_PREVIOUS = re.compile(
    rf"^{_POLITE}(?:previous|last|go back to the previous)(?:\s+(?:song|track|video|one))?{_END}", re.I
)
_TIMER = re.compile(
    rf"^{_POLITE}(?:set\s+(?:a\s+)?|start\s+(?:a\s+)?)?timer\s+for\s+(\d+(?:\.\d+)?|an?|one|half\s+an?)\s*"
    rf"(seconds?|secs?|minutes?|mins?|hours?|hrs?)(?:\s+for\s+(.+?))?{_END}",
    re.I,
)

_PLACES = r"(youtube|google|wikipedia|spotify|amazon|maps)"
_SEARCH_ON = re.compile(rf"^{_POLITE}(?:search|look up|find)\s+(?:on\s+)?{_PLACES}\s+for\s+(.+?){_END}", re.I)
_SEARCH_X_ON = re.compile(rf"^{_POLITE}(?:search(?:\s+for)?|look up|find|play)\s+(.+?)\s+on\s+{_PLACES}{_END}", re.I)
_OPEN_SITE = re.compile(rf"^{_POLITE}(?:open|go to)\s+(?:the\s+)?([\w.\- ]+?)(?:\s+website)?{_END}", re.I)

# ORION's own windows and cards, opened without the brain ("show me my calendar").
_SHOW = rf"^{_POLITE}(?:open|show|bring up|pull up)(?:\s+me)?\s+"
_DESK = re.compile(rf"{_SHOW}(?:the\s+|my\s+)?(?:orion\s+)?(?:desk|dashboard){_END}", re.I)
_MEMORY_VIEW = re.compile(rf"{_SHOW}(?:my\s+|the\s+|your\s+)(?:memory|memories|diary|memory viewer){_END}", re.I)
_SHOW_DAY = re.compile(
    rf"{_SHOW}(?:my\s+|the\s+)(?:calendar|schedule|day|agenda)(?:\s+for)?(?:\s+(today|tomorrow))?{_END}", re.I
)
_SHOW_INBOX = re.compile(rf"{_SHOW}(?:my\s+|the\s+)(?:inbox|emails|mail){_END}", re.I)
_SHOW_LIST = re.compile(rf"{_SHOW}(?:my\s+|the\s+)(?:to-?do\s+)?(?:list|to-?dos){_END}", re.I)
_LOCK = re.compile(rf"^{_POLITE}lock\s+(?:the\s+|my\s+)?(?:pc|computer|laptop|screen){_END}", re.I)
_CANCEL_SHUTDOWN = re.compile(rf"^{_POLITE}(?:cancel|stop|abort)\s+(?:the\s+)?(?:shut ?down|restart){_END}", re.I)

_APP_TOOLS = {
    "open": "open_app",
    "launch": "open_app",
    "start": "open_app",
    "close": "close_app",
    "quit": "close_app",
    "exit": "close_app",
    "switch to": "switch_to_app",
    "go to": "switch_to_app",
}


@dataclass
class Quick:
    tool: str
    args: dict = field(default_factory=dict)
    reply: str = ""  # fixed reply; empty: use what the tool says ("Opened Spotify.")


def _amount(word: str) -> float:
    word = word.lower()
    if word in ("a", "an", "one"):
        return 1.0
    if word.startswith("half"):
        return 0.5
    return float(word)


def match(text: str, is_app: Callable[[str], bool] = lambda _n: False) -> Quick | None:
    text = text.strip()
    if not text or len(text) > 80:
        return None
    if _DESK.match(text):
        return Quick("open_desk", reply="Here's your Desk, sir.")
    if _MEMORY_VIEW.match(text):
        return Quick("open_memory_viewer", reply="Here's what I remember, sir.")
    m = _SHOW_DAY.match(text)
    if m:
        day = (m.group(1) or "today").lower()
        return Quick("calendar_events", {"day": day}, reply=f"Here's your {'day' if day == 'today' else day}, sir.")
    if _SHOW_INBOX.match(text):
        return Quick("check_inbox", reply="Here's your inbox, sir.")
    if _SHOW_LIST.match(text):
        return Quick("list_todos")
    if _LOCK.match(text):
        return Quick("lock_pc", reply="Locking, sir.")
    if _CANCEL_SHUTDOWN.match(text):
        return Quick("cancel_shutdown")
    m = _TIMER.match(text)
    if m:
        amount, unit, label = _amount(m.group(1)), m.group(2).lower(), (m.group(3) or "").strip()
        minutes = amount / 60 if unit.startswith("s") else amount * 60 if unit.startswith("h") else amount
        return Quick("set_timer", {"minutes": minutes, "label": label}, "")
    if _PLAY_PAUSE.match(text):
        return Quick("play_pause", reply="Done, sir.")
    if _NEXT.match(text):
        return Quick("next_track", reply="Next one, sir.")
    if _PREVIOUS.match(text):
        return Quick("previous_track", reply="Previous one, sir.")
    m = _SEARCH_ON.match(text)
    if m:
        return Quick("search", {"query": m.group(2).strip(), "where": m.group(1).lower()})
    m = _SEARCH_X_ON.match(text)
    if m:
        return Quick("search", {"query": m.group(1).strip(), "where": m.group(2).lower()})
    m = _APP.match(text)
    if m:
        name = m.group(2)
        # Only a real Start-menu app ("open spotify"), not "open the file notes.txt" or "start a timer".
        if is_app(name):
            return Quick(_APP_TOOLS[m.group(1).lower()], {"name": name})
    m = _OPEN_SITE.match(text)
    if m:
        from orion.tools.web import SITES, looks_like_site

        site = m.group(1).strip().lower()
        if site.removesuffix(".com") in SITES or looks_like_site(site):
            return Quick("open_website", {"url": site})
    return None
