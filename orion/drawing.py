"""Drawing on screen (Phase 7b): "show me how to save as PDF", "where's the mute button?", and your pen.

ORION finds the buttons by name (UI Automation, orion.tools.ui_control) and draws a glowing outline
with a numbered label around each, on a see-through layer above everything. The layer never takes
your clicks: you click the real button underneath. A small panel lists the steps; "Next" finds the
next step's button once the previous one has opened its menu or dialog.

Drawings are data, never code, like cards: a list of rectangles and short labels, checked here.
The pen (Ctrl+Alt+N): draw on the screen with the mouse; Esc or Ctrl+Alt+N again wipes it.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from orion.speech_text import strip_emoji

MAX_MARKS = 8
MAX_STEPS = 10
MAX_LABEL = 60
MAX_STEP = 140
SHOW_SECONDS = 25.0  # a drawing fades by itself after this
DONE_FOR_NOW = (
    " The steps panel shows the rest and the user presses Next there. Call no more tools now: just tell the user"
    " this step in one short sentence."
)


def _text(value: Any, limit: int) -> str:
    text = " ".join(strip_emoji(str(value)).split())
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def _rect(value: Any) -> list[int] | None:
    if not isinstance(value, list | tuple) or len(value) != 4:
        return None
    if not all(isinstance(v, int | float) and not isinstance(v, bool) for v in value):
        return None
    left, top, right, bottom = (int(v) for v in value)
    if not (-20000 < left < right < 40000 and -20000 < top < bottom < 40000):
        return None
    return [left, top, right, bottom]


def clean_drawing(data: Any) -> dict | None:
    """A safe drawing, or None. {"title", "marks": [{"rect", "label", "n"}], "steps": [str], "current": int}"""
    if not isinstance(data, dict):
        return None
    marks = []
    for raw in (data.get("marks") or [])[:MAX_MARKS]:
        if not isinstance(raw, dict):
            continue
        rect = _rect(raw.get("rect"))
        if rect is None:
            continue
        n = raw.get("n", 0)
        marks.append(
            {
                "rect": rect,
                "label": _text(raw.get("label", ""), MAX_LABEL),
                "n": n if isinstance(n, int) and 0 <= n <= 99 else 0,
            }
        )
    steps = [_text(s, MAX_STEP) for s in (data.get("steps") or [])[:MAX_STEPS] if str(s).strip()]
    if not marks and not steps:
        return None
    current = data.get("current", 0)
    seconds = data.get("seconds", SHOW_SECONDS)
    return {
        "title": _text(data.get("title", ""), 80),
        "marks": marks,
        "steps": steps,
        "current": current if isinstance(current, int) and 0 <= current < max(1, len(steps)) else 0,
        "seconds": float(seconds) if isinstance(seconds, int | float) and 3 <= seconds <= 120 else SHOW_SECONDS,
    }


def to_logical(rect: list[int], screens: list[tuple[int, int, int, int, float]]) -> tuple[int, list[float]] | None:
    """A rectangle in physical pixels (UI Automation) → (screen index, rectangle in that screen's Qt pixels).

    screens: (x, y, width, height, scale) as Qt gives them; Qt keeps each screen's top-left corner in
    physical pixels and scales from there."""
    cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
    for i, (x, y, w, h, scale) in enumerate(screens):
        if x <= cx < x + w * scale and y <= cy < y + h * scale:
            return i, [(rect[0] - x) / scale, (rect[1] - y) / scale, (rect[2] - x) / scale, (rect[3] - y) / scale]
    return None


# -- walkthroughs ------------------------------------------------------------------------


def split_steps(steps: str) -> list[tuple[str, str]]:
    """'File: open the File menu; Save As: choose Save As' → [(target, what to do)].

    A step without 'target:' uses its quoted words or the words after click/press/open/choose."""
    out = []
    for raw in re.split(r"\s*(?:;|\n|\s\|\s)\s*", steps or ""):
        raw = re.sub(r"^\s*(?:\d+[.)]|step \d+:?|-)\s*", "", raw, flags=re.IGNORECASE).strip()
        if not raw:
            continue
        if ":" in raw and len(raw.split(":", 1)[0]) <= 40:
            target, what = (p.strip() for p in raw.split(":", 1))
        else:
            what = raw
            quoted = re.search(r"['\"“‘](.+?)['\"”’]", raw)
            verb = re.search(
                r"\b(?:click|press|tap|open|choose|select|pick)\s+(?:on\s+)?(?:the\s+)?(.+?)(?:\s+(?:button|menu|tab|link|option))?(?:[,.]|$)",
                raw,
                re.IGNORECASE,
            )
            target = quoted.group(1) if quoted else (verb.group(1) if verb else "")
        out.append((target.strip(" '\"."), what or target))
    return out[:MAX_STEPS]


@dataclass
class Walkthrough:
    title: str
    steps: list[tuple[str, str]]
    current: int = 0


@dataclass
class Pointer:
    """The drawing tools. `find` is Clicker.find; `draw` sends a drawing to the windows (or None to wipe)."""

    find: Callable[[list[str]], tuple[list, str, str]]
    draw: Callable[[dict | None], None] = lambda _drawing: None
    walk: Walkthrough | None = None
    _log: list = field(default_factory=list)

    def _show(self, title: str, marks: list[dict], steps: list[str], current: int = 0) -> None:
        drawing = clean_drawing({"title": title, "marks": marks, "steps": steps, "current": current})
        if drawing is not None:
            self.draw(drawing)

    def point_at(self, what: str) -> str:
        """Highlight a button, menu or tab on screen (by its name) so the user can see where it is. Clicks nothing."""
        if not (what or "").strip():
            return "Point at what? Ask the user."
        found, app, refusal = self.find([what])
        if refusal:
            return refusal
        _target, el, problem = found[0]
        if el is None:
            return problem
        self._show(f"{el.name}", [{"rect": list(el.rect), "label": el.name, "n": 0}], [])
        return f"Highlighted {el.label} in {app or 'the app in front'}."

    def show_me(self, steps: str, title: str = "") -> str:
        """A step-by-step walkthrough drawn on the app in front: each step's button is outlined and numbered, one
        step at a time (the user clicks it, then 'Next'). Clicks nothing itself."""
        parsed = split_steps(steps)
        if not parsed:
            return "No steps given. Write them as 'Button: what to do; Next button: what to do'."
        self.walk = Walkthrough(_text(title or "How to do it", 80), parsed)
        return self._step()

    def next_step(self) -> str:
        """Go to the next step of the walkthrough on screen. Only when the user says 'next' (never right after
        show_me: the user does each step first)."""
        if self.walk is None:
            return "There's no walkthrough on screen."
        if self.walk.current + 1 >= len(self.walk.steps):
            self.clear_drawing()
            return "That was the last step."
        self.walk.current += 1
        return self._step()

    def _step(self) -> str:
        walk = self.walk
        assert walk is not None
        target, what = walk.steps[walk.current]
        texts = [f"{i + 1}. {w}" for i, (_t, w) in enumerate(walk.steps)]
        marks, note = [], ""
        # The step's button, or else the one its words name ("Insert Table: click Insert" -> "Insert").
        candidates = [t for t in dict.fromkeys([target, *(_t for _t, _w in split_steps(what))]) if t]
        if candidates:
            found, _app, refusal = self.find(candidates)
            if refusal:
                note = refusal
            else:
                hit = next(((t, el) for t, el, _p in found if el is not None), None)
                if hit is not None:
                    el = hit[1]
                    marks.append({"rect": list(el.rect), "label": f"{walk.current + 1}. {what}", "n": walk.current + 1})
                else:
                    note = found[0][2]
        self._show(walk.title, marks, texts, walk.current)
        step = f"Step {walk.current + 1} of {len(walk.steps)}: {what}."
        if marks:
            step += " It's outlined on screen."
        else:
            step += f" ({note} It's listed in the steps panel instead.)" if note else " It's in the steps panel."
        return step + DONE_FOR_NOW

    def clear_drawing(self) -> str:
        """Wipe ORION's drawing off the screen."""
        self.walk = None
        self.draw(None)
        return "Cleared."


# -- circle while you talk (orion.ui.circle) -------------------------------------------------

CIRCLE_MIN = 24  # a stroke smaller than this (a click, a wobble) is not a circle
CIRCLE_MARGIN = 6  # read a little outside the line, so letters under it are not cut


def stroke_box(points: list[tuple[float, float]], min_size: int = CIRCLE_MIN) -> tuple[int, int, int, int] | None:
    """The box (left, top, width, height) round a drawn stroke, or None if it's too small to be a circle."""
    if len(points) < 3:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    left, top, right, bottom = min(xs), min(ys), max(xs), max(ys)
    if right - left < min_size or bottom - top < min_size:
        return None
    return (
        int(left) - CIRCLE_MARGIN,
        int(top) - CIRCLE_MARGIN,
        int(right - left) + 2 * CIRCLE_MARGIN,
        int(bottom - top) + 2 * CIRCLE_MARGIN,
    )
