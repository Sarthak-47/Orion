"""Answer cards: small glass cards on screen beside your work (an inbox list, your day, a saved draft).

Cards are data, never code. A card is a small dict that is checked and trimmed here; the windows'
process only draws text from it. Cards come from ORION's own tools (their results), never from the
brain writing markup, so nothing the brain or an email says can put anything else on screen.

    {"kind": "list" | "table" | "text", "title": str, "lines": [str], "rows": [[str, ...]], "note": str}

Charts and timelines are data too: numbers and short labels, drawn by the windows' own code.

    {"kind": "chart", ..., "bars": [[label, value], ...], "unit": "%", "top": 100}
    {"kind": "timeline", ..., "items": [[time, text, state], ...]}   state: "", "now" or "done"
"""

from __future__ import annotations

from typing import Any

from orion.speech_text import strip_emoji

KINDS = ("list", "table", "text", "chart", "timeline")
STATES = ("", "now", "done")
MAX_BARS = 8
MAX_ITEMS = 10
MAX_TITLE = 80
MAX_LINES = 12
MAX_LINE = 220
MAX_COLUMNS = 4
MAX_CELL = 80
MAX_NOTE = 160


def _text(value: Any, limit: int) -> str:
    text = " ".join(strip_emoji(str(value)).split())  # one line, no emojis
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def make_card(kind: str, title: str, lines=(), rows=(), note: str = "", **extra) -> dict:
    return clean_card(
        {"kind": kind, "title": title, "lines": list(lines), "rows": [list(r) for r in rows], "note": note, **extra}
    )


def chart_card(title: str, bars, unit: str = "", top: float | None = None, note: str = "") -> dict | None:
    """A bar chart: [(label, value)]. `top` is the full-bar value (100 for percentages); default: the biggest."""
    return make_card("chart", title, note=note, bars=[list(b) for b in bars], unit=unit, top=top)


def timeline_card(title: str, items, note: str = "") -> dict | None:
    """A timeline: [(time, text, state)], state "" / "now" / "done"."""
    return make_card("timeline", title, note=note, items=[list(i) for i in items])


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    value = float(value)
    return value if value == value and abs(value) < 1e12 else None  # no NaN, no absurd sizes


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
    card = {
        "kind": data["kind"],
        "title": title,
        "lines": [line for line in lines if line],
        "rows": rows,
        "note": _text(data.get("note", ""), MAX_NOTE),
    }
    if data["kind"] == "chart":
        bars = []
        for bar in data.get("bars") or []:
            if isinstance(bar, list | tuple) and len(bar) == 2 and _number(bar[1]) is not None and _number(bar[1]) >= 0:
                bars.append([_text(bar[0], 24), _number(bar[1])])
        if not bars:
            return None
        bars = bars[:MAX_BARS]
        top = _number(data.get("top"))
        biggest = max(v for _l, v in bars)
        card["bars"] = bars
        card["top"] = top if top is not None and top >= biggest and top > 0 else (biggest or 1.0)
        card["unit"] = _text(data.get("unit", ""), 6)
    elif data["kind"] == "timeline":
        items = []
        for item in data.get("items") or []:
            if isinstance(item, list | tuple) and len(item) in (2, 3):
                state = item[2] if len(item) == 3 and item[2] in STATES else ""
                items.append([_text(item[0], 12), _text(item[1], 90), state])
        if not items:
            return None
        card["items"] = items[:MAX_ITEMS]
        if len(items) > MAX_ITEMS:
            card["note"] = _text(f"{len(items) - MAX_ITEMS} more. " + card["note"], MAX_NOTE)
    return card
