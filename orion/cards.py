"""Answer cards: small glass cards on screen beside your work (an inbox list, your day, a saved draft).

Cards are data, never code. A card is a small dict that is checked and trimmed here; the windows'
process only draws text from it. Cards come from ORION's own tools (their results), never from the
brain writing markup, so nothing the brain or an email says can put anything else on screen.

    {"kind": "list" | "table" | "text", "title": str, "lines": [str], "rows": [[str, ...]], "note": str}

Charts and timelines are data too: numbers and short labels, drawn by the windows' own code.

    {"kind": "chart", ..., "bars": [[label, value], ...], "unit": "%", "top": 100}
    {"kind": "timeline", ..., "items": [[time, text, state], ...]}   state: "", "now" or "done"

Plots, diagrams and maps (Phase 8) too: points, boxes with grid places, and coordinates.

    {"kind": "plot", ..., "points": [[x, y or None], ...], "marks": [[x, y, label], ...]}
    {"kind": "diagram", ..., "boxes": [[label, column, row], ...], "arrows": [[from, to, label], ...]}
    {"kind": "map", ..., "places": [[name, lat, lon], ...]}
"""

from __future__ import annotations

from typing import Any

from orion.speech_text import strip_emoji

KINDS = ("list", "table", "text", "chart", "timeline", "plot", "diagram", "map")
MAX_POINTS = 400
MAX_MARKS = 6
MAX_BOXES = 12
MAX_ARROWS = 18
MAX_PLACES = 6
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
    elif data["kind"] == "plot":
        points = []
        for point in (data.get("points") or [])[:MAX_POINTS]:
            if isinstance(point, list | tuple) and len(point) == 2 and _number(point[0]) is not None:
                y = point[1]
                points.append([_number(point[0]), _number(y) if y is not None else None])
        if sum(1 for _x, y in points if y is not None) < 2:
            return None
        card["points"] = points
        card["marks"] = [
            [_number(m[0]), _number(m[1]), _text(m[2], 20)]
            for m in (data.get("marks") or [])[:MAX_MARKS]
            if isinstance(m, list | tuple) and len(m) == 3 and None not in (_number(m[0]), _number(m[1]))
        ]
    elif data["kind"] == "diagram":
        boxes = []
        for box in (data.get("boxes") or [])[:MAX_BOXES]:
            if not (isinstance(box, list | tuple) and len(box) == 3):
                return None
            col, row = box[1], box[2]
            if not all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 8 for v in (col, row)):
                return None
            boxes.append([_text(box[0], 32), col, row])
        arrows = []
        for arrow in (data.get("arrows") or [])[:MAX_ARROWS]:
            if isinstance(arrow, list | tuple) and len(arrow) == 3:
                a, b = arrow[0], arrow[1]
                if all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v < len(boxes) for v in (a, b)):
                    arrows.append([a, b, _text(arrow[2], 14)])
        if len(boxes) < 2 or not arrows or len({(b[1], b[2]) for b in boxes}) != len(boxes):
            return None
        card["boxes"], card["arrows"] = boxes, arrows
    elif data["kind"] == "map":
        places = []
        for place in (data.get("places") or [])[:MAX_PLACES]:
            if isinstance(place, list | tuple) and len(place) == 3:
                lat, lon = _number(place[1]), _number(place[2])
                if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
                    places.append([_text(place[0], 40), lat, lon])
        if not places:
            return None
        card["places"] = places
    return card
