"""Per-request tool hints: when a question clearly needs a tool, say so right next to the question.

Small models sometimes answer from imagination ("22°C in Delhi") or announce a tool ("let me check,
one moment") without calling it. A one-line hint beside the question fixes most of that.
(orion.tools.selector also picks tools by meaning; these keywords are the reliable backstop.)
"""

from __future__ import annotations

import re

_HINTS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"weather|forecast|rain|temperature|humid|sunny|cloudy|hot outside|cold outside|umbrella",
            re.IGNORECASE,
        ),
        "Weather question: call the weather tool with the city named (if no city was named, ask which).",
    ),
    (
        re.compile(r"battery|charge|charging|cpu|ram\b|memory|disk|storage|space left", re.IGNORECASE),
        "Call the pc_status tool for this.",
    ),
    (
        re.compile(
            r"screen|this error|this window|what am i looking at|what does this say|read this|on my monitor",
            re.IGNORECASE,
        ),
        "Call the read_screen tool for this.",
    ),
    (
        re.compile(r"(which|what) apps?|apps? (are )?(open|running)|open windows|running programs", re.IGNORECASE),
        "Call the running_apps tool for this.",
    ),
    (
        re.compile(r"\bfile\b|folder|documents|downloads|desktop|\.txt|\.md|\.csv|\.json|\.env", re.IGNORECASE),
        "Use read_file or list_folder for this (they refuse secret files).",
    ),
    (
        re.compile(
            r"\d\s*(%|percent|per cent|times|x|\*|/|plus|minus|divided|\^)\s*(of\s*)?\d|square root|sqrt", re.IGNORECASE
        ),
        "Use the calculate tool for the arithmetic.",
    ),
]

# The brain promising to look something up (without having called a tool).
PROMISE = re.compile(
    r"\b(let me (check|look|see|find|get|fetch)|i'?ll (check|look|get|fetch|find)"
    r"|i am (checking|looking|getting|fetching)|i'm (checking|looking|getting|fetching)"
    r"|one moment|just a moment|give me a (moment|second)|hold on)\b",
    re.IGNORECASE,
)


_TOOL_NAMES = re.compile(r"\b(weather|pc_status|running_apps|read_file|list_folder|calculate|read_screen)\b")


def keyword_tools(user_text: str) -> set[str]:
    """Tools named by the hints whose keywords appear in the question."""
    found: set[str] = set()
    for pattern, hint in _HINTS:
        if pattern.search(user_text):
            found |= set(_TOOL_NAMES.findall(hint))
    return found


def tool_hints(user_text: str, available: set[str]) -> str:
    """Hints for the tools this question seems to need (only tools that are actually available)."""
    out = []
    for pattern, hint in _HINTS:
        needed = re.findall(r"\b(weather|pc_status|running_apps|read_file|calculate|read_screen)\b", hint)
        if pattern.search(user_text) and any(n in available for n in needed):
            out.append(hint)
    return " ".join(out)
