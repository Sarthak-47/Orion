"""Clicking in apps (Phase 7b, Tier 1): "click Save", "open the File menu", "press Play in Spotify".

APIs first, then the accessibility tree, pixels last: ORION finds the button by the name the app
gives it for screen readers (Windows UI Automation), and presses it the way a screen reader does
(Invoke / Toggle / Select / Expand). Only when an element offers none of those is the mouse used,
at the element's own position, and the pointer is put back.

Safety rules (checked right before each click):
- Only in the window in front (or the app you name, brought to the front first).
- Never in ORION's own windows, terminals, or Windows' own security and system tools.
- **The risky-button rule:** a button that would send, post, pay, buy, delete, install, sign in or
  out, or agree to something is never pressed. ORION points at it on screen and you click it.
- Exactly one match: if two buttons have the same name, ORION says so instead of guessing.
- A disabled or off-screen element isn't clicked.
"""

from __future__ import annotations

import ctypes
import os
import re
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from orion.tools.typist import TERMINAL_CLASSES, TERMINALS

WALK_BUDGET = 2.0  # seconds
WALK_MAX = 3000  # elements

# Words on a button that make it risky: ORION points at it and you press it yourself.
RISKY = re.compile(
    r"\b(send|post|publish|share|tweet|reply all|submit|pay|payment|buy|purchase|order|checkout|check out|"
    r"donate|transfer|delete|remove|erase|wipe|discard|empty|format|reset|uninstall|install|update now|"
    r"restart|shut ?down|sign ?out|log ?out|sign ?in|log ?in|subscribe|unsubscribe|accept|agree|allow|"
    r"grant|authori[sz]e|confirm|approve|yes|ok|apply|save password|unlock|end task|kill|block|report)\b",
    re.IGNORECASE,
)
# Apps ORION never clicks in, whatever the button: Windows' security and system tools.
NO_CLICK_APPS = TERMINALS | {
    "systemsettings",
    "control",
    "mmc",
    "regedit",
    "taskmgr",
    "securityhealthui",
    "securityhealthhost",
    "consent",
    "credentialuibroker",
    "lockapp",
    "msconfig",
    "gpedit",
    "keepass",
    "keepassxc",
    "1password",
    "bitwarden",
}
CLICKABLE = (
    "ButtonControl",
    "MenuItemControl",
    "HyperlinkControl",
    "TabItemControl",
    "ListItemControl",
    "CheckBoxControl",
    "RadioButtonControl",
    "TreeItemControl",
    "SplitButtonControl",
    "ComboBoxControl",
    "DataItemControl",
    "ImageControl",
    "TextControl",  # a label you can click (some apps)
)
_WEAK = {"TextControl", "ImageControl"}  # used only when nothing better has the name


@dataclass
class Element:
    name: str
    kind: str  # UI Automation control type name, e.g. "ButtonControl"
    rect: tuple[int, int, int, int]  # left, top, right, bottom, in screen pixels
    enabled: bool = True
    ref: object = field(default=None, repr=False, compare=False)  # the live control

    @property
    def label(self) -> str:
        what = self.kind.removesuffix("Control").replace("MenuItem", "menu item").replace("TabItem", "tab")
        return f"'{self.name}' ({what.lower()})"

    @property
    def visible(self) -> bool:
        left, top, right, bottom = self.rect
        return right - left > 2 and bottom - top > 2


def _words(text: str) -> str:
    text = re.sub(r"\(.*?\)|&|\.\.\.|…", " ", text or "")  # "Save (Ctrl+S)", "&File", "Open..."
    return " ".join(re.sub(r"[^\w\s+'-]", " ", text.lower()).split())


def _target(target: str) -> str:
    target = _words(target)
    for filler in ("the ", "button ", "menu ", "tab "):
        target = target.removeprefix(filler)
    for filler in (" button", " menu", " tab", " link", " option"):
        target = target.removesuffix(filler)
    return target


def match_score(name: str, target: str) -> float:
    """How well an element's name matches what you said: 1 exact, less for partial, 0 none."""
    name, target = _words(name), _target(target)
    if not name or not target:
        return 0.0
    if name == target:
        return 1.0
    if name.startswith(target + " ") or name.endswith(" " + target):
        return 0.8
    if re.search(rf"\b{re.escape(target)}\b", name):
        return 0.6 if len(target) >= 3 else 0.0
    return 0.0


def pick(elements: Iterable[Element], target: str, strict: bool = False) -> tuple[Element | None, str]:
    """The one element meaning `target`, or None and why not. `strict` (for clicking): a partial match may
    add at most one word ("Export" -> "Export PDF", never "Save" -> "Save to playlist")."""
    scored = []
    for el in elements:
        score = match_score(el.name, target)
        if score and el.visible:
            scored.append((score - (0.15 if el.kind in _WEAK else 0.0), el))
    if not scored:
        return None, f"I couldn't find '{target}' in that window."
    best = max(s for s, _ in scored)
    top = [el for s, el in scored if s == best]
    distinct = {(el.name, el.rect) for el in top}
    if len(distinct) > 1:
        names = ", ".join(sorted({el.label for el in top})[:4])
        return None, f"There's more than one '{target}' ({names}). Which one: can you say more, sir?"
    chosen = top[0]
    if strict and best < 1.0:
        extra = len(_words(chosen.name).split()) - len(_target(target).split())
        if extra > 1:
            return None, f"The closest is {chosen.label}. Is that the one? If so, say its full name."
    if not chosen.enabled:
        return None, f"{chosen.label} is greyed out right now, so it can't be clicked."
    return chosen, ""


def is_risky(name: str) -> bool:
    return bool(RISKY.search(name or ""))


# -- the live window ---------------------------------------------------------------------


def _foreground() -> tuple[int, int, str, str]:
    from orion.tools.typist import _foreground as fg

    return fg()


def window_refusal(name: str, cls: str, pid: int) -> str:
    if pid == os.getpid():
        return "That's ORION's own window; click into the app you mean first."
    if name in NO_CLICK_APPS or cls in TERMINAL_CLASSES:
        return "That's a terminal or one of Windows' system or security tools; ORION never clicks there."
    return ""


def live_elements(hwnd: int) -> list[Element]:
    """The named, clickable elements in a window (time-limited: big pages have thousands)."""
    from orion.uia import uia

    ua = uia()
    found: list[Element] = []
    deadline = time.perf_counter() + WALK_BUDGET
    root = ua.ControlFromHandle(hwnd)
    if root is None:
        return found
    for count, (control, _depth) in enumerate(ua.WalkControl(root, maxDepth=40)):
        if count >= WALK_MAX or time.perf_counter() > deadline:
            break
        try:
            kind = control.ControlTypeName
            if kind not in CLICKABLE or control.IsOffscreen:
                continue
            name = (control.Name or "").strip()
            if not name or len(name) > 120:
                continue
            if kind == "EditControl" and control.IsPassword:
                continue
            r = control.BoundingRectangle
            found.append(Element(name, kind, (r.left, r.top, r.right, r.bottom), bool(control.IsEnabled), control))
        except Exception:
            continue
    return found


def press(el: Element) -> str:
    """Press it like a screen reader does; the mouse only as the last resort. Returns how."""
    from orion.uia import uia

    ua = uia()
    c = el.ref
    for pattern_id, act, how in (
        (ua.PatternId.InvokePattern, "Invoke", "pressed"),
        (ua.PatternId.TogglePattern, "Toggle", "toggled"),
        (ua.PatternId.SelectionItemPattern, "Select", "selected"),
        (ua.PatternId.ExpandCollapsePattern, "Expand", "opened"),
    ):
        try:
            pattern = c.GetPattern(pattern_id)
            if pattern:
                getattr(pattern, act)()
                return how
        except Exception:
            continue
    if not _point_is_inside(el):
        raise ClickRefused(f"{el.label} is covered by another window, so it wasn't clicked.")
    _mouse_click(el.rect)
    return "clicked"


class ClickRefused(Exception):
    pass


def _point_is_inside(el: Element) -> bool:
    """The mouse would land on the element's own window (not on something covering it)."""
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    x, y = (el.rect[0] + el.rect[2]) // 2, (el.rect[1] + el.rect[3]) // 2
    try:
        own = user32.GetAncestor(el.ref.NativeWindowHandle or el.ref.GetTopLevelControl().NativeWindowHandle, 2)
    except Exception:
        return False
    hit = user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(x, y)), 2)  # GA_ROOT
    return bool(own) and hit == own


def _mouse_click(rect: tuple[int, int, int, int]) -> None:
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    old = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(old))
    x, y = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
    user32.SetCursorPos(x, y)
    user32.mouse_event(0x0002, 0, 0, 0, 0)  # left down
    user32.mouse_event(0x0004, 0, 0, 0, 0)  # left up
    time.sleep(0.05)
    user32.SetCursorPos(old.x, old.y)


# -- the tools -----------------------------------------------------------------------------


class Clicker:
    def __init__(
        self,
        apps=None,
        point: Callable[[list[dict], str], None] | None = None,
        foreground: Callable[[], tuple[int, int, str, str]] = _foreground,
        elements: Callable[[int], list[Element]] | None = None,
        press_fn: Callable[[Element], str] = press,
    ) -> None:
        self._apps = apps
        self.point = point or (lambda _marks, _title: None)  # draws on screen (orion.drawing)
        self._foreground = foreground
        self._elements = elements or live_elements
        self._press = press_fn
        self.ready = sys.platform == "win32" or elements is not None

    def _window(self, app: str) -> tuple[int, str, str]:
        """(hwnd, app name, refusal)"""
        if app and self._apps is not None:
            self._apps.switch_to_app(app)
            time.sleep(0.4)
        hwnd, pid, name, cls = self._foreground()
        if not hwnd:
            return 0, "", "No window is in front."
        refusal = window_refusal(name, cls, pid)
        if not refusal and app and not _same_app(name, app):
            refusal = f"{app} didn't come to the front, so nothing was clicked."
        return hwnd, name, refusal

    def _with_uia(self, fn):
        if self._elements is not live_elements:
            return fn()
        from orion.uia import uia

        with uia().UIAutomationInitializerInThread():
            return fn()

    def click(self, target: str, app: str = "") -> str:
        """Click a button, menu, tab or link by its name in the app in front (or `app`). Never presses risky
        buttons (send, pay, delete, install, sign in, agree, ...): those are pointed at for the user to click."""
        if not self.ready:
            return "Clicking in apps only works on Windows."
        if not (target or "").strip():
            return "Click what? Ask the user for the button's name."
        hwnd, name, refusal = self._window(app)
        if refusal:
            return f"Didn't click anything: {refusal}"

        def run() -> str:
            el, problem = pick(self._elements(hwnd), target, strict=True)
            if el is None:
                return problem
            if is_risky(el.name):
                self.point([mark(el, f"Click {el.name} yourself")], "This one's yours to press")
                return (
                    f"{el.label} could send, pay, delete or agree to something, so ORION doesn't press it. "
                    "It's highlighted on screen for the user to click."
                )
            try:
                how = self._press(el)
            except ClickRefused as exc:
                return str(exc)
            return f"{how.capitalize()} {el.label} in {name or 'the app in front'}."

        return self._with_uia(run)

    def find(self, targets: list[str]) -> tuple[list[tuple[str, Element | None, str]], str, str]:
        """For drawing: each target's element in the window in front. ([(target, element, problem)], app, refusal)"""
        hwnd, pid, name, cls = self._foreground()
        if not hwnd:
            return [], "", "No window is in front."
        if pid == os.getpid():
            return [], "", "ORION's own window is in front; click into the app you mean first."

        def run():
            elements = self._elements(hwnd)
            return [(t, *pick(elements, t)) for t in targets]

        return self._with_uia(run), name, ""


def _same_app(process: str, app: str) -> bool:
    app = app.lower().replace(" ", "")
    return bool(process) and (process in app or app in process or app.startswith(process[:4]))


def mark(el: Element, label: str, number: int = 0) -> dict:
    return {"rect": list(el.rect), "label": label, "n": number}
