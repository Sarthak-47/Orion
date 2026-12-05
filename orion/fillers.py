"""Short filler lines ORION says the moment a slow tool starts, so it is never silent.

They are made once in ORION's voice when it starts, so they play instantly. A filler is only said
when ORION hasn't said anything yet in this reply, and at most once per reply. It promises nothing
("One moment, sir."), so it can never be a false claim.
"""

from __future__ import annotations

import random
from collections import deque

FILLERS = (
    "One moment, sir.",
    "Right away, sir.",
    "On it, sir.",
    "Just a second, sir.",
    "Give me a moment, sir.",
    "Certainly, sir.",
)

# Tools that take long enough (a second or more) for silence to feel like lag.
SLOW_TOOLS = frozenset(
    {
        "weather",
        "read_screen",
        "search",
        "open_website",
        "create_document",
        "read_file",
        "list_folder",
        "running_apps",
        "run_routine",
        "type_text",
        "open_app",
        "check_inbox",
        "urgent_emails",
        "search_mail",
        "read_email",
        "draft_reply",
        "draft_email",
        "add_tentative_event",
    }
)


class FillerPicker:
    """Picks a filler, never one of the last few said."""

    def __init__(self, lines=FILLERS, recent: int = 3, rng: random.Random | None = None) -> None:
        self.lines = tuple(lines)
        self._recent: deque[str] = deque(maxlen=min(recent, len(self.lines) - 1))
        self._rng = rng or random.Random()

    def pick(self) -> str:
        choices = [line for line in self.lines if line not in self._recent] or list(self.lines)
        line = self._rng.choice(choices)
        self._recent.append(line)
        return line


def wants_filler(tool_names) -> bool:
    return any(name in SLOW_TOOLS for name in tool_names)
