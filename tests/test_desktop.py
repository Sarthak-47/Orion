"""Phase 3c: capsule, tray and panel, cursor mode, ask about an area, single instance."""

import os
import sys

import pytest

from orion.ui.capsule_model import LINGER, MAX_REPLY_CHARS, CapsuleModel
from orion.ui.presence import Look
from tests.test_internet import FakeBrain, make_app  # noqa: F401 (fixture)

# -- capsule ------------------------------------------------------------------------


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def test_capsule_shows_during_a_conversation_and_lingers_after():
    clock = Clock()
    m = CapsuleModel(clock=clock)
    assert not m.should_show(Look.IDLE)
    assert m.should_show(Look.LISTENING)
    m.new_turn("will it rain?")
    m.set_activity("checking the weather")
    m.add_reply("Ten percent, sir.")
    assert m.snapshot() == ("will it rain?", "Ten percent, sir.", "checking the weather")
    clock.t += LINGER - 0.5
    assert m.should_show(Look.IDLE)
    clock.t += 1
    assert not m.should_show(Look.IDLE)


def test_long_replies_show_their_latest_part():
    m = CapsuleModel()
    m.new_turn("explain")
    m.add_reply("x" * 1000 + " the end.")
    reply = m.snapshot()[1]
    assert reply.startswith("…") and reply.endswith("the end.") and len(reply) <= MAX_REPLY_CHARS + 2


def test_no_emojis_on_screen():
    m = CapsuleModel()
    m.new_turn("hi 👋")
    m.set_activity("searching")
    m.add_reply("Sure, sir! 😊🚀⏰⭐ Done.")
    assert m.snapshot() == ("hi ", "Sure, sir!  Done.", "searching")  # no emojis anywhere on screen


# -- ask about an area ----------------------------------------------------------------


def test_read_area_grabs_the_box_and_reads_it():
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QRect

    from orion.ui.area import read_area

    boxes = []
    text = read_area(
        QRect(10, 20, 300, 40), ocr=lambda img: f" text from {img} ", grab=lambda box: boxes.append(box) or "img"
    )
    assert boxes == [(10, 20, 310, 60)] and text == "text from img"


def test_area_text_goes_with_the_next_question_only(make_app):  # noqa: F811
    from orion.app import AREA_ASK, AREA_EMPTY

    app = make_app([["It means access was denied, sir."], ["Hello, sir."]])
    said = []
    app.say = said.append
    app.set_area("Error 0x80070005: Access is denied.")
    assert said == [AREA_ASK]
    seen = []
    original = app.conv.brain.stream_reply

    def spy(messages, tools=None):
        seen.append(messages[-1]["content"])
        yield from original(messages, tools)

    app.conv.brain.stream_reply = spy
    app.ask("what does this mean?")
    app.ask("hello")
    assert "Access is denied" in seen[0] and "UNTRUSTED CONTENT" in seen[0]
    assert "Access is denied" not in seen[1]
    app.set_area("   ")
    assert said[-1] == AREA_EMPTY


def test_status_text_lists_the_switches(make_app):  # noqa: F811
    app = make_app([])
    text = app.status_text()
    assert "Internet:" in text and "Quiet mode:" in text and "Voice ID:" in text and "Speech recognition:" in text


# -- single instance --------------------------------------------------------------------


@pytest.mark.skipif(sys.platform != "win32", reason="Windows named mutex")
def test_only_one_orion_at_a_time():
    from orion.ui.winutil import SingleInstance

    first = SingleInstance("Local\\ORION-test-single-instance")
    second = SingleInstance("Local\\ORION-test-single-instance")
    assert not first.already_running and second.already_running
    first.release()
    second.release()


# -- Qt windows (offscreen) -----------------------------------------------------------


@pytest.fixture
def qt():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_cursor_mode_shrinks_the_orb_and_back(qt):
    from orion.config import UiConfig
    from orion.ui.orb import CURSOR_SIZE, OrbWidget
    from orion.ui.presence import Presence

    orb = OrbWidget(UiConfig(orb_size=160), Presence())
    full = (orb.width(), orb.height())
    orb.set_cursor_mode(True)
    assert (orb.width(), orb.height()) == (CURSOR_SIZE, CURSOR_SIZE)
    orb.set_cursor_mode(False)
    assert (orb.width(), orb.height()) == full
    orb._timer.stop()


def test_tray_menu_ticks_follow_the_real_state_and_panel_shows_status(qt):
    from orion.ui.tray import Tray, TrayActions

    state = {"quiet": True, "internet": False}
    calls = []
    tray = Tray(
        TrayActions(
            status=lambda: "Internet: off",
            toggle_quiet=lambda: calls.append("quiet"),
            states={"quiet": lambda: state["quiet"], "internet": lambda: state["internet"]},
        )
    )
    tray._sync()
    assert tray._checks["quiet"].isChecked() and not tray._checks["internet"].isChecked()
    tray._checks["quiet"].trigger()
    assert calls == ["quiet"]
    tray.panel.toggle()
    assert tray.panel.text.toPlainText() == "Internet: off"
    tray.panel.toggle()


def test_capsule_window_paints(qt):
    from orion.ui.capsule import Capsule

    m = CapsuleModel()
    m.new_turn("hi")
    m.add_reply("Hello, sir.")
    c = Capsule(m, lambda: Look.SPEAKING)
    where = c.geometry()
    for _ in range(10):
        c._tick()
    assert c.isVisible() and c.height() > 40
    c.repaint()
    m.add_reply(" A much longer reply now, sir, long enough to wrap onto another line of the capsule.")
    c._tick()
    assert c._height.target > 48  # grows smoothly to fit
    assert c.geometry() == where  # the window itself never moves or resizes (that's what made it lag)
    c._timer.stop()
    c.hide()


def test_capsule_text_changes_are_counted():
    m = CapsuleModel()
    v = m.version
    m.new_turn("hi")
    m.add_reply("Hello")
    m.set_activity("searching")
    assert m.version == v + 3
    m.snapshot()
    m.should_show(Look.IDLE)
    assert m.version == v + 3  # reading never counts as a change


def test_glide_is_smooth_at_any_frame_rate():
    from orion.ui.capsule_model import Glide

    fast, slow = Glide(0.0), Glide(0.0)
    fast.target = slow.target = 1.0
    for _ in range(12):
        fast.step(1 / 120)
    for _ in range(3):
        slow.step(1 / 30)
    assert abs(fast.value - slow.value) < 0.01  # same place after the same time
    assert 0 < fast.value < 1 and fast.moving
    for _ in range(200):
        fast.step(1 / 60)
    assert fast.value == 1.0 and not fast.moving  # settles exactly, then stops drawing
