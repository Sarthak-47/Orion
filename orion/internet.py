"""The internet switch: understanding your on/off commands and your yes/no answers.

Only *your* words can flip the switch, matched by fixed patterns here; the brain has no tool for it,
so nothing it reads (a file, a web page) can turn the internet on. The gatekeeper enforces the
switch: a tool marked needs_internet is refused while it is off, unless you said yes for that request.
"""

from __future__ import annotations

import re

ON, OFF, STATUS = "on", "off", "status"
MAX_COMMAND_CHARS = 70  # a switch command is short; long sentences that mention the internet are questions

_ON = [
    r"\b(turn|switch)\s+on\s+(the\s+)?internet\b",
    r"\b(turn|switch)\s+(the\s+)?internet\s+on\b",
    r"\binternet\s+(access\s+)?on\b",
    r"\b(enable|allow)\s+(the\s+)?internet\b",
    r"\bgo\s+online\b",
    r"\byou\s+(can|may)\s+use\s+the\s+internet\b",
    r"\bconnect\s+to\s+the\s+internet\b",
]
_OFF = [
    r"\b(turn|switch)\s+off\s+(the\s+)?internet\b",
    r"\b(turn|switch)\s+(the\s+)?internet\s+off\b",
    r"\binternet\s+(access\s+)?off\b",
    r"\b(disable|block)\s+(the\s+)?internet\b",
    r"\bgo\s+offline\b",
    r"\bstay\s+offline\b",
    r"\b(don'?t|do\s+not)\s+use\s+the\s+internet\b",
    r"\bno\s+more\s+internet\b",
]
_STATUS = [
    r"\b(is|are)\s+(the\s+)?internet\s+(on|off|enabled|allowed|switched\s+on)\b",
    r"\binternet\s+status\b",
    r"\bare\s+you\s+(online|offline)\b",
    r"\bcan\s+you\s+use\s+the\s+internet\b",
]

_YES = re.compile(
    r"^\s*(yes|yeah|yep|yup|sure|ok|okay|go\s+ahead|do\s+it|please\s+do|go\s+online|allowed|fine|alright|of\s+course)\b",
    re.IGNORECASE,
)
_NO = re.compile(
    r"^\s*(no|nope|nah|don'?t|do\s+not|not\s+now|stay\s+offline|cancel|never\s*mind|skip\s+it)\b",
    re.IGNORECASE,
)


def _any(patterns: list[str], text: str) -> bool:
    return any(re.search(p, text, re.IGNORECASE) for p in patterns)


def parse_command(text: str) -> str | None:
    """ON, OFF or STATUS if this is a command about the internet switch, else None."""
    text = text.strip()
    if not text or len(text) > MAX_COMMAND_CHARS:
        return None
    if _any(_STATUS, text):
        return STATUS
    # "How do I turn on the internet on my phone?" is a question about something else, not a command.
    if re.match(r"\s*(how|what|why|when|where|who|which)\b", text, re.IGNORECASE) or re.search(
        r"\b(my|his|her|their)\s+(phone|laptop|pc|computer|router|wifi|tv)\b", text, re.IGNORECASE
    ):
        return None
    if _any(_OFF, text):  # checked before ON: "don't go online" must not turn it on
        return OFF
    if _any(_ON, text):
        return ON
    return None


def yes_or_no(text: str) -> bool | None:
    """Your answer to "may I go online?": True, False, or None if it isn't an answer."""
    if _NO.search(text):
        return False
    if _YES.search(text):
        return True
    return None


class InternetNeeded(Exception):
    """A tool needs the internet while the switch is off: ORION must ask first."""

    def __init__(self, activity: str = "") -> None:
        super().__init__(activity or "this")
        self.activity = activity


INTERNET_OFF = "The internet is off"
ASK = "That needs the internet, sir. Shall I go online for it?"
WENT_ON = "Internet is now on, sir."
WENT_OFF = "Internet is now off, sir. I'll ask before going online."
ALREADY_ON = "The internet is already on, sir."
ALREADY_OFF = "The internet is already off, sir. I'll ask before going online."
IS_ON = "The internet is on, sir."
IS_OFF = "The internet is off, sir. I ask before going online."
DECLINED = "Okay, sir. I'll stay offline."
