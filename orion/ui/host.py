"""The windows' process: the orb, the capsule, the tray, the type box and the panels.

Started by orion.ui.link. It has the whole of its own Python to itself, so the orb and the capsule
stay smooth however busy speech recognition, the voice and the brain are in the main process.
"""

from __future__ import annotations

import threading
from collections.abc import Callable

from orion.ui.presence import Look, Presence


class WindowsState:
    """What the main process last told the windows (levels, panel text). Read by the windows."""

    def __init__(self) -> None:
        self.speaking = False
        self.voice = 0.0
        self.mic = 0.0
        self.quiet = False
        self.status = "ORION is starting ..."
        self.states: dict[str, bool] = {}
        self.trace = ""

    def presence(self) -> Presence:
        return Presence(
            speaking=lambda: self.speaking,
            voice_level=lambda: self.voice,
            mic_level=lambda: self.mic,
            quiet=lambda: self.quiet,
            ears=lambda: self.states.get("hands_free", False),
            listening_in=lambda: self.states.get("listening_in", False),
        )


def apply(msg: tuple, state: WindowsState, presence, capsule, commands: dict[str, Callable[..., None]]) -> bool:
    """Carry out one message from the main process. False when the windows should close."""
    kind = msg[0]
    if kind == "lv":
        state.speaking, state.voice, state.mic, state.quiet = msg[1], msg[2], msg[3], msg[4]
    elif kind == "p":
        if msg[1] == "set":
            presence.set(Look(msg[2]))
        elif msg[1] == "note":
            presence.note(msg[2], msg[3])
        elif msg[1] == "flash":
            presence.flash_error()
    elif kind == "c":
        getattr(capsule, msg[1])(msg[2])  # new_turn / add_reply / set_activity
    elif kind == "lp":
        presence.low_power = bool(msg[1])
    elif kind == "mood":
        presence.mood = str(msg[1])
    elif kind == "st":
        state.status, state.states = msg[1], dict(msg[2])
    elif kind == "tr":
        state.trace = msg[1]
    elif kind in ("desk", "memview"):
        show = commands.get("show_desk" if kind == "desk" else "show_memory")
        if show is not None:
            show(msg[1])
    elif kind == "confirm":
        show = commands.get("show_confirm")
        if show is not None:
            show(msg[1])
    elif kind == "confirm_close":
        close = commands.get("close_confirm")
        if close is not None:
            close(msg[1])
    elif kind == "scene":
        show = commands.get("show_scene")
        if show is not None:
            show(msg[1], msg[2])
    elif kind == "card":
        show = commands.get("show_card")
        if show is not None:
            show(msg[1])
    elif kind == "cmd":
        if msg[1] == "quit":
            return False
        action = commands.get(msg[1])
        if action is not None:
            action()
    return True


def run_windows(conn, cfg) -> None:
    """Entry point of the windows' process."""
    from orion.ui.orb import OrbUi
    from orion.ui.tray import TrayActions

    lock = threading.Lock()

    def send(msg: tuple) -> None:
        try:
            with lock:
                conn.send(msg)
        except (OSError, EOFError, ValueError):
            pass  # the main process is gone; this one closes when the pipe ends

    state = WindowsState()
    presence = state.presence()
    holder: dict = {}
    tray = TrayActions(
        status=lambda: state.status,
        toggle_orb=lambda: holder["ui"].toggle_orb(),
        toggle_quiet=lambda: send(("tray", "toggle_quiet")),
        toggle_internet=lambda: send(("tray", "toggle_internet")),
        toggle_cursor_mode=lambda: holder["ui"].toggle_cursor_mode(),
        self_check=lambda: send(("tray", "self_check")),
        show_debug=lambda: holder["ui"].toggle_debug(),
        open_output=lambda: send(("tray", "open_output")),
        google_sign_in=lambda: send(("tray", "google_sign_in")),
        open_desk=lambda: send(("tray", "open_desk")),
        open_memory=lambda: send(("tray", "open_memory")),
        toggle_hands_free=lambda: send(("tray", "toggle_hands_free")),
        clear_cards=lambda: holder["ui"].clear_cards(),
        quit=lambda: send(("tray", "quit")),
        states={
            "quiet": lambda: state.states.get("quiet", False),
            "internet": lambda: state.states.get("internet", False),
            "hands_free": lambda: state.states.get("hands_free", False),
            "orb": lambda: holder["ui"].orb_visible,
            "cursor": lambda: holder["ui"].cursor_mode,
        },
    )
    ui = OrbUi(
        cfg,
        presence,
        on_typed=lambda text: send(("typed", text)),
        latest_trace=lambda: state.trace,
        tray=tray,
        on_area=lambda text: send(("area", text)),
        on_ui=lambda *args: send(("ui", *args)),
    )
    holder["ui"] = ui
    commands = {
        "open_type_box": ui.open_type_box,
        "toggle_debug": ui.toggle_debug,
        "toggle_orb": ui.toggle_orb,
        "toggle_cursor": ui.toggle_cursor_mode,
        "open_area": ui.open_area_picker,
        "show_card": ui.show_card,
        "clear_cards": ui.clear_cards,
        "show_desk": ui.show_desk,
        "show_memory": ui.show_memory,
        "show_confirm": ui.show_confirm,
        "close_confirm": ui.close_confirm,
        "show_scene": ui.show_scene,
        "toggle_pen": ui.toggle_pen,
    }

    def listen() -> None:
        while True:
            try:
                msg = conn.recv()
            except (EOFError, OSError):
                return  # the main process ended: close the windows too
            if not apply(msg, state, presence, ui.capsule_model, commands):
                return

    try:
        ui.run(listen)
    except KeyboardInterrupt:
        pass
