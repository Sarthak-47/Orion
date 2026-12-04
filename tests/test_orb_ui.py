"""The Qt orb draws without errors (skipped where PySide6 isn't installed, e.g. CI)."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from orion.config import UiConfig  # noqa: E402
from orion.ui.orb import OrbUi  # noqa: E402
from orion.ui.presence import Look, Presence  # noqa: E402


def test_orb_paints_every_look_and_type_box_sends_text():
    typed = []
    state = {"look": Look.IDLE}

    class Fixed(Presence):
        def look(self):
            return state["look"]

    ui = OrbUi(UiConfig(orb_size=160), Fixed(), on_typed=typed.append)
    for look in Look:
        state["look"] = look
        ui.orb._tick()
        img = ui.orb.grab().toImage()
        centre = img.pixelColor(80, 80)
        assert centre.alpha() > 0  # something was drawn in the middle
    ui.box.edit.setText("  what time is it  ")
    ui.box._send()
    assert typed == ["what time is it"]
    assert ui.box.edit.text() == ""
    ui.orb._timer.stop()


def test_worker_error_is_raised_on_the_main_thread():
    ui = OrbUi(UiConfig(orb_size=120), Presence(), on_typed=lambda _t: None)

    def boom():
        raise RuntimeError("worker failed")

    with pytest.raises(RuntimeError, match="worker failed"):
        ui.run(boom)
    ui.orb._timer.stop()


def test_debug_panel_shows_the_latest_trace():
    from orion.conversation import Trace
    from orion.ui.debug_panel import DebugPanel

    trace = {"t": None}
    panel = DebugPanel(lambda: trace["t"])
    panel.toggle()
    assert "Nothing yet" in panel.text.toPlainText()
    trace["t"] = Trace(question="how's my battery?", reply="95 percent, sir.")
    panel.refresh()
    assert "how's my battery?" in panel.text.toPlainText()
    panel.toggle()
    assert not panel.isVisible()
