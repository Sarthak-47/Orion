"""Where the Desk's cards go, and how the diary reads: plain Python (no Qt), so CI tests it too."""

from __future__ import annotations

COLUMN = 380
GAP = 14


def columns_for(width: int) -> int:
    return max(1, min(3, (width - GAP) // (COLUMN + GAP)))


def place(heights: list[int], columns: int) -> list[tuple[int, int]]:
    """(column, top) for each card: each goes into the shortest column so far."""
    tops = [0] * columns
    out = []
    for h in heights:
        col = tops.index(min(tops))
        out.append((col, tops[col]))
        tops[col] += h + GAP
    return out


def diary_text(pages: list[dict]) -> str:
    if not pages:
        return "No diary pages yet. A page is written for each day you talk to ORION."
    out = []
    for page in pages:
        n = int(page.get("requests", 0))
        out.append(f"{page.get('day', '')}  ({n} request{'s' if n != 1 else ''})\n{page.get('text', '')}")
    return "\n\n".join(out)
