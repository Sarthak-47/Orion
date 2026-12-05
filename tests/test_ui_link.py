"""The windows run in their own process; the link between them and ORION's main process."""

import multiprocessing as mp
import os
import threading
import time

import pytest

from orion.ui.capsule_model import CapsuleModel
from orion.ui.host import WindowsState, apply
from orion.ui.link import UiClient, UiSide
from orion.ui.presence import Look


def test_messages_drive_the_orb_capsule_and_panels():
    state = WindowsState()
    presence = state.presence()
    capsule = CapsuleModel()
    ran = []
    commands = {"toggle_orb": lambda: ran.append("orb")}

    assert apply(("p", "set", "listening"), state, presence, capsule, commands)
    assert presence.look() is Look.LISTENING
    apply(("p", "set", "idle"), state, presence, capsule, commands)
    apply(("lv", True, 0.6, 0.0, False), state, presence, capsule, commands)
    assert presence.look() is Look.SPEAKING and presence.level(Look.SPEAKING) == 0.6
    apply(("lv", False, 0.0, 0.0, True), state, presence, capsule, commands)
    assert presence.look() is Look.QUIET
    apply(("p", "note", "online", 3.0), state, presence, capsule, commands)
    assert presence.caption(Look.IDLE) == "online"
    apply(("c", "new_turn", "weather?"), state, presence, capsule, commands)
    apply(("c", "add_reply", "Sunny, sir."), state, presence, capsule, commands)
    apply(("c", "set_activity", "checking the weather"), state, presence, capsule, commands)
    assert capsule.snapshot() == ("weather?", "Sunny, sir.", "🌦 checking the weather")
    apply(("lp", True), state, presence, capsule, commands)
    assert presence.low_power
    apply(("st", "Internet: off", {"quiet": True}), state, presence, capsule, commands)
    apply(("tr", "Request at 10:00"), state, presence, capsule, commands)
    assert state.status == "Internet: off" and state.states == {"quiet": True} and state.trace == "Request at 10:00"
    apply(("cmd", "toggle_orb"), state, presence, capsule, commands)
    assert ran == ["orb"]
    assert apply(("cmd", "quit"), state, presence, capsule, commands) is False


class FakeProc:
    pid = None

    def join(self, timeout=None):
        pass

    def is_alive(self):
        return False


def test_client_sends_to_the_windows_and_acts_on_what_they_say():
    mine, theirs = mp.Pipe(duplex=True)
    typed, quiet = [], []
    side = UiSide(
        on_typed=typed.append,
        on_tray={"toggle_quiet": lambda: quiet.append(1)},
        levels=lambda: (True, 0.5, 0.0, False),
        status=lambda: "all good",
        states=lambda: {"quiet": False},
        trace_text=lambda: "trace",
    )
    client = UiClient(cfg=None, side=side, start_process=lambda _cfg: (mine, FakeProc()))
    got = []

    def collect():
        while True:
            try:
                got.append(theirs.recv())
            except (EOFError, OSError):
                return

    reader = threading.Thread(target=collect, daemon=True)
    reader.start()

    def worker():
        client.presence.set(Look.THINKING)
        client.capsule_model.add_reply("Hi")
        client.open_type_box()
        theirs.send(("typed", "hello"))
        theirs.send(("tray", "toggle_quiet"))
        deadline = time.monotonic() + 3
        while (not typed or not quiet or not any(m[0] == "st" for m in got)) and time.monotonic() < deadline:
            time.sleep(0.01)

    client.run(worker)
    reader.join(timeout=3)
    assert typed == ["hello"] and quiet == [1]
    assert ("p", "set", "thinking") in got
    assert ("c", "add_reply", "Hi") in got
    assert ("cmd", "open_type_box") in got
    assert ("lv", True, 0.5, 0.0, False) in got
    assert ("st", "all good", {"quiet": False}) in got and ("tr", "trace") in got
    assert got[-1] == ("cmd", "quit")  # the windows are told to close when ORION stops
    client.send(("p", "flash"))  # after closing: ignored, no error


def test_a_crash_in_the_windows_never_stops_orion():
    mine, theirs = mp.Pipe(duplex=True)
    client = UiClient(cfg=None, side=UiSide(), start_process=lambda _cfg: (mine, FakeProc()))
    done = threading.Event()

    def worker():
        theirs.close()  # the windows' process died
        time.sleep(0.2)
        client.presence.note("still here")  # no error
        client.capsule_model.new_turn("hi")
        done.set()

    client.run(worker)
    assert done.is_set() and not client.ui_alive


def test_the_windows_process_starts_and_closes_cleanly():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # inherited by the new process
    from orion.config import UiConfig
    from orion.ui.link import _spawn

    conn, proc = _spawn(UiConfig(orb_size=120, hide_from_capture=False))
    try:
        conn.send(("p", "set", "speaking"))
        conn.send(("c", "new_turn", "hello"))
        conn.send(("lv", True, 0.4, 0.0, False))
        conn.send(("cmd", "toggle_cursor"))
        time.sleep(1.0)
        assert proc.is_alive()
        conn.send(("cmd", "quit"))
        proc.join(timeout=20)
        assert proc.exitcode == 0
    finally:
        if proc.is_alive():
            proc.terminate()
