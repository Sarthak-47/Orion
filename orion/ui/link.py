"""ORION's windows run in a process of their own; this is the link to them (no Qt here).

Speech recognition, the voice and the brain keep Python busy. When the windows lived in the same
process they had to wait their turn, so the orb and the capsule stuttered exactly while ORION was
thinking or speaking. Now the windows (orb, capsule, tray, type box, panels) run in a second
process (orion.ui.host) and this side only sends them small messages through a pipe:

  to the windows                          from the windows
  ("p", "set", look)  orb mode            ("typed", text)  the type box
  ("p", "note", text, seconds)            ("area", text)   text read from a dragged box
  ("p", "flash")      error flicker       ("tray", name)   a tray menu choice
  ("lp", on)          low-power frames
  ("c", method, text) capsule text
  ("lv", speaking, voice, mic, quiet)  levels, ~60 times a second while they change
  ("st", status, states)  tray panel text and ticks, once a second
  ("tr", text)        "What ORION sees"
  ("cmd", name)       open_type_box, toggle_debug, toggle_orb, toggle_cursor, open_area, quit
"""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

LEVEL_RATE = 1 / 60
STATUS_EVERY = 1.0
LEVEL_KEEPALIVE = 0.5  # levels are re-sent this often even when unchanged
COMMANDS = ("open_type_box", "toggle_debug", "toggle_orb", "toggle_cursor", "open_area", "quit")
_FOCUS = {"open_type_box", "toggle_debug", "open_area", "toggle_pen"}  # these windows take the keyboard


def _allow_focus(pid: int | None) -> None:
    """Windows lets a background app bring a window to the front only right after it received its own
    hotkey. That hotkey arrives here, so this process passes the right on to the windows' process."""
    if sys.platform == "win32" and pid:
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(int(pid))


class RemotePresence:
    """Stands in for orion.ui.presence.Presence on this side: what the orb should show."""

    def __init__(self, send: Callable[[tuple], None]) -> None:
        self._send = send
        self._low_power = False
        self._mood = ""

    def set(self, mode) -> None:
        self._send(("p", "set", str(getattr(mode, "value", mode))))

    def flash_error(self) -> None:
        self._send(("p", "flash"))

    def note(self, text: str, seconds: float = 2.5) -> None:
        self._send(("p", "note", text, float(seconds)))

    @property
    def low_power(self) -> bool:
        return self._low_power

    @property
    def mood(self) -> str:
        return self._mood

    @mood.setter
    def mood(self, mood: str) -> None:
        self._mood = str(mood)
        self._send(("mood", self._mood))

    @low_power.setter
    def low_power(self, on: bool) -> None:
        self._low_power = bool(on)
        self._send(("lp", self._low_power))


class RemoteCapsule:
    """Stands in for the capsule's CapsuleModel on this side."""

    def __init__(self, send: Callable[[tuple], None]) -> None:
        self._send = send

    def new_turn(self, user_text: str) -> None:
        self._send(("c", "new_turn", user_text))

    def add_reply(self, chunk: str) -> None:
        self._send(("c", "add_reply", chunk))

    def set_activity(self, activity: str) -> None:
        self._send(("c", "set_activity", activity))


@dataclass
class UiSide:
    """What this side gives the windows, and what it does when they say something."""

    on_typed: Callable[[str], None] = lambda _text: None
    on_area: Callable[[str], None] = lambda _text: None
    on_tray: dict[str, Callable[[], None]] = field(default_factory=dict)
    on_ui: Callable[..., None] = lambda *_args: None  # clicks in the Desk and the memory viewer
    levels: Callable[[], tuple[bool, float, float, bool]] = lambda: (False, 0.0, 0.0, False)
    status: Callable[[], str] = lambda: "ORION is running."
    states: Callable[[], dict[str, bool]] = dict
    trace_text: Callable[[], str] = lambda: ""


class UiClient:
    """The windows' process, seen from here. Same calls as the old in-process OrbUi."""

    def __init__(self, cfg, side: UiSide, start_process: Callable | None = None) -> None:
        self.cfg = cfg
        self.side = side
        self._start_process = start_process or _spawn
        self._conn = None
        self._proc = None
        self._lock = threading.Lock()
        self._closed = threading.Event()
        self.presence = RemotePresence(self.send)
        self.capsule_model = RemoteCapsule(self.send)
        self.ui_alive = False

    # -- sending -------------------------------------------------------------------------------

    def send(self, msg: tuple) -> None:
        conn = self._conn
        if conn is None or self._closed.is_set():
            return
        try:
            with self._lock:
                conn.send(msg)
        except (OSError, EOFError, ValueError):
            self.ui_alive = False  # the windows are gone; ORION keeps working without them

    def _command(self, name: str) -> None:
        if name in _FOCUS:
            _allow_focus(getattr(self._proc, "pid", None))
        self.send(("cmd", name))

    def open_type_box(self) -> None:
        self._command("open_type_box")

    def toggle_debug(self) -> None:
        self._command("toggle_debug")

    def toggle_orb(self) -> None:
        self._command("toggle_orb")

    def toggle_cursor_mode(self) -> None:
        self._command("toggle_cursor")

    def open_area_picker(self) -> None:
        self._command("open_area")

    def show_card(self, card: dict) -> None:
        self.send(("card", card))

    def clear_cards(self) -> None:
        self._command("clear_cards")

    def show_desk(self, data: dict) -> None:
        _allow_focus(getattr(self._proc, "pid", None))
        self.send(("desk", data))

    def show_confirm(self, card: dict) -> None:
        _allow_focus(getattr(self._proc, "pid", None))
        self.send(("confirm", card))

    def close_confirm(self, card_id: str) -> None:
        self.send(("confirm_close", card_id))

    def show_scene(self, kind: str, data: dict | None) -> None:
        """A drawing on screen, a 3D model, a quiz, or a quiz answer's mark (Phase 7b)."""
        if kind in ("model", "quiz"):
            _allow_focus(getattr(self._proc, "pid", None))
        self.send(("scene", kind, data))

    def toggle_pen(self) -> None:
        self._command("toggle_pen")

    def show_memory(self, data: dict) -> None:
        _allow_focus(getattr(self._proc, "pid", None))
        self.send(("memview", data))

    def quit(self) -> None:
        self.send(("cmd", "quit"))

    # -- receiving -----------------------------------------------------------------------------

    def handle(self, msg: tuple) -> None:
        kind = msg[0]
        if kind == "typed":
            self.side.on_typed(msg[1])
        elif kind == "area":
            self.side.on_area(msg[1])
        elif kind == "ui":
            self.side.on_ui(*msg[1:])
        elif kind == "tray":
            action = self.side.on_tray.get(msg[1])
            if action is not None:
                action()

    def _read(self) -> None:
        while not self._closed.is_set():
            try:
                msg = self._conn.recv()
            except (EOFError, OSError):
                break
            try:
                self.handle(msg)
            except Exception as exc:  # one bad message must not stop the link
                print(f"\n  [windows] {exc}")
        self.ui_alive = False

    def _pump(self) -> None:
        """Levels ~60 times a second while they change; the panel's text once a second."""
        last_levels = None
        levels_at = status_at = 0.0
        last_status = last_trace = None
        while not self._closed.wait(LEVEL_RATE):
            now = time.monotonic()
            try:
                speaking, voice, mic, quiet = self.side.levels()
                levels = (bool(speaking), round(float(voice), 3), round(float(mic), 3), bool(quiet))
                if levels != last_levels or now - levels_at > LEVEL_KEEPALIVE:
                    self.send(("lv", *levels))
                    last_levels, levels_at = levels, now
                if now - status_at >= STATUS_EVERY:
                    status_at = now
                    status = (self.side.status(), self.side.states())
                    if status != last_status:
                        self.send(("st", *status))
                        last_status = status
                    trace = self.side.trace_text()
                    if trace != last_trace:
                        self.send(("tr", trace))
                        last_trace = trace
            except Exception as exc:  # the windows are an extra; never let them stop ORION
                print(f"\n  [windows] {exc}")

    # -- running -------------------------------------------------------------------------------

    def run(self, worker: Callable[[], None]) -> None:
        """Start the windows' process, then run `worker` here until it finishes."""
        self._conn, self._proc = self._start_process(self.cfg)
        self.ui_alive = True
        threading.Thread(target=self._read, daemon=True, name="ui-read").start()
        threading.Thread(target=self._pump, daemon=True, name="ui-pump").start()
        try:
            worker()
        finally:
            self.quit()
            self._closed.set()
            proc = self._proc
            if proc is not None and hasattr(proc, "join"):
                proc.join(timeout=3)
                if proc.is_alive():
                    proc.terminate()
            try:
                self._conn.close()
            except OSError:
                pass


def _spawn(cfg):
    """Start orion.ui.host in a new process, joined to this one by a pipe."""
    import multiprocessing as mp

    from orion.ui.host import run_windows

    ctx = mp.get_context("spawn")
    mine, theirs = ctx.Pipe(duplex=True)
    proc = ctx.Process(target=run_windows, args=(theirs, cfg), daemon=True, name="orion-windows")
    proc.start()
    theirs.close()
    return mine, proc
