"""Diagram cards: boxes and arrows (a flow, steps, how things connect), laid out by ORION's own code.

The brain gives the shape as plain text, never as drawing code:

    "Start -> Read input -> Valid?; Valid? -> Save [yes]; Valid? -> Show error [no]; Show error -> Read input"

Steps are joined by "->", chains are separated by ";" or new lines, and "[label]" after a step labels the
arrow into it. ORION places the boxes in rows (each step below the one before it) and draws them.
"""

from __future__ import annotations

import re

MAX_NODES = 12
MAX_EDGES = 18
MAX_LABEL = 32
MAX_EDGE_LABEL = 14
MAX_COLUMNS = 4
MAX_ROWS = 8


class DiagramError(ValueError):
    pass


def _label(text: str, limit: int) -> str:
    text = " ".join(text.split()).strip(" -")
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def parse_flow(text: str) -> tuple[list[str], list[tuple[int, int, str]]]:
    """'A -> B -> C; B -> D [no]' -> (['A', 'B', 'C', 'D'], [(0, 1, ''), (1, 2, ''), (1, 3, 'no')])."""
    nodes: list[str] = []
    index: dict[str, int] = {}
    edges: list[tuple[int, int, str]] = []

    def node(name: str) -> int:
        key = name.lower()
        if key not in index:
            if len(nodes) >= MAX_NODES:
                raise DiagramError(f"At most {MAX_NODES} boxes fit on a card.")
            index[key] = len(nodes)
            nodes.append(name)
        return index[key]

    for chain in re.split(r"[;\n]+", text or ""):
        steps = [s for s in re.split(r"\s*(?:->|→|=>)\s*", chain.strip()) if s.strip()]
        previous = None
        for step in steps:
            m = re.match(r"^(.*?)\s*\[([^\]]*)\]\s*$", step)
            name, edge_label = (m.group(1), m.group(2)) if m else (step, "")
            name = _label(name, MAX_LABEL)
            if not name:
                continue
            current = node(name)
            if previous is not None and previous != current:
                edge = (previous, current, _label(edge_label, MAX_EDGE_LABEL))
                if edge[:2] not in {e[:2] for e in edges}:
                    edges.append(edge)
            previous = current
    if len(nodes) < 2 or not edges:
        raise DiagramError("A diagram needs at least two steps joined by '->'.")
    return nodes, edges[:MAX_EDGES]


def place(nodes: list[str], edges: list[tuple[int, int, str]]) -> list[tuple[int, int]]:
    """(column, row) for each box: a box sits one row below the boxes that lead to it (loops back up are
    ignored for this), and boxes in the same row are spread across the columns."""
    rows = [0] * len(nodes)
    forward = [(a, b) for a, b, _l in edges if a < b] or [(a, b) for a, b, _l in edges]
    for _ in range(len(nodes)):
        changed = False
        for a, b in forward:
            if rows[b] < rows[a] + 1 and rows[a] + 1 < MAX_ROWS:
                rows[b] = rows[a] + 1
                changed = True
        if not changed:
            break
    # A row with too many boxes overflows into the next row (and the rows below move down).
    used: dict[int, int] = {}
    shift = 0
    placed: dict[int, tuple[int, int]] = {}
    for i in sorted(range(len(nodes)), key=lambda i: (rows[i], i)):
        row = rows[i] + shift
        if used.get(row, 0) >= MAX_COLUMNS:
            shift += 1
            row += 1
        row = min(row, MAX_ROWS - 1)
        while used.get(row, 0) >= MAX_COLUMNS and row > 0:
            row -= 1  # the last row is full: squeeze into one above
        placed[i] = (used.get(row, 0), row)
        used[row] = used.get(row, 0) + 1
    return [placed[i] for i in range(len(nodes))]


def diagram_card(text: str, title: str = "") -> dict | None:
    from orion.cards import make_card

    nodes, edges = parse_flow(text)
    spots = place(nodes, edges)
    return make_card(
        "diagram",
        title or "Diagram",
        boxes=[[name, col, row] for name, (col, row) in zip(nodes, spots, strict=True)],
        arrows=[[a, b, label] for a, b, label in edges],
    )


class Diagrams:
    """The show_diagram tool."""

    def __init__(self, show_card=lambda _card: None) -> None:
        self.show_card = show_card

    def show_diagram(self, flow: str, title: str = "") -> str:
        """Draw a diagram of steps or connections on screen: flow is steps joined by '->', chains separated by
        ';', and '[label]' after a step labels the arrow into it, e.g. 'Start -> Valid? ; Valid? -> Save [yes]
        ; Valid? -> Fix it [no]'. Use it for flowcharts, processes, cycles and how things connect."""
        try:
            card = diagram_card(flow, title)
        except DiagramError as exc:
            return f"Couldn't draw it: {exc}"
        if card is None:
            return "Couldn't draw it."
        self.show_card(card)
        return f"The diagram ({len(card['boxes'])} boxes) is on screen. Describe it in one or two sentences."
