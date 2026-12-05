"""Answer cards: small glass cards on screen beside your work (an inbox list, your day, a saved draft).

Cards are data, never code. A card is a small dict that is checked and trimmed here; the windows'
process only draws text from it. Cards come from ORION's own tools (their results), never from the
brain writing markup, so nothing the brain or an email says can put anything else on screen.

    {"kind": "list" | "table" | "text", "title": str, "lines": [str], "rows": [[str, ...]], "note": str}
"""

from __future__ import annotations

from typing import Any

from orion.speech_text import strip_emoji

KINDS = ("list", "table", "text")
MAX_TITLE = 80
MAX_LINES = 12
MAX_LINE = 220
MAX_COLUMNS = 4
MAX_CELL = 80
MAX_NOTE = 160


def _text(value: Any, limit: int) -> str:
    text = " ".join(strip_emoji(str(value)).split())  # one line, no emojis
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def make_card(kind: str, title: str, lines=(), rows=(), note: str = "") -> dict:
    return clean_card(
        {"kind": kind, "title": title, "lines": list(lines), "rows": [list(r) for r in rows], "note": note}
    )


def clean_card(data: Any) -> dict | None:
    """A safe, trimmed card, or None if this isn't a card."""
    if not isinstance(data, dict) or data.get("kind") not in KINDS:
        return None
    title = _text(data.get("title", ""), MAX_TITLE)
    if not title:
        return None
    raw_lines = data.get("lines") or []
    raw_rows = data.get("rows") or []
    if not isinstance(raw_lines, list | tuple) or not isinstance(raw_rows, list | tuple):
        return None
    lines = [_text(line, MAX_LINE) for line in raw_lines[:MAX_LINES]]
    if len(raw_lines) > MAX_LINES:
        lines[-1] = f"... and {len(raw_lines) - MAX_LINES + 1} more"
    rows = [
        [_text(cell, MAX_CELL) for cell in row[:MAX_COLUMNS]]
        for row in raw_rows[:MAX_LINES]
        if isinstance(row, list | tuple)
    ]
    return {
        "kind": data["kind"],
        "title": title,
        "lines": [line for line in lines if line],
        "rows": rows,
        "note": _text(data.get("note", ""), MAX_NOTE),
    }
