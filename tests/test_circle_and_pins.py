"""Circle while you talk, and pinned or wide cards."""

from __future__ import annotations

import os
import threading
import time

import pytest

from orion.cards import make_card
from orion.drawing import CIRCLE_MARGIN as MARGIN
from orion.drawing import stroke_box
from tests.test_internet import FakeBrain, make_app  # noqa: F401 (fixture)


@pytest.fixture
def qt():
    pytest.importorskip("PySide6")  # CI has no Qt
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


# -- the circle ------------------------------------------------------------------------------------


def test_the_box_round_a_circle():
    loop = [(100, 100), (200, 90), (210, 160), (110, 170), (100, 100)]
    assert stroke_box(loop) == (100 - MARGIN, 90 - MARGIN, 110 + 2 * MARGIN, 80 + 2 * MARGIN)
    assert stroke_box([(5, 5), (8, 9), (10, 6)]) is None  # a wobble, not a circle
    assert stroke_box([(0, 0), (300, 2), (600, 1)]) is None  # a flat line
    assert stroke_box([(0, 0)]) is None


def test_circled_text_goes_with_what_you_said(make_app):  # noqa: F811
    app = make_app([["That's a permission error, sir."], ["Hello, sir."]])
    said = []
    app.say = said.append
    seen = []
    original = app.conv.brain.stream_reply

    def spy(messages, tools=None):
        seen.append(messages[-1]["content"])
        yield from original(messages, tools)

    app.conv.brain.stream_reply = spy
    app.expect_circle()
    # The text is read while you're still being transcribed: the question waits for it.
    threading.Timer(0.2, lambda: app.set_circle("Error 0x80070005: Access is denied.")).start()
    started = time.monotonic()
    app.ask("what does this mean?")
    assert time.monotonic() - started >= 0.15
    app.ask("hello")
    assert "Access is denied" in seen[0] and "UNTRUSTED CONTENT" in seen[0]
    assert "Access is denied" not in seen[1]
    assert said == []  # quiet, unlike Ctrl+Alt+P
    assert "access is denied" in " ".join(app.tools._untrusted)  # it came from the screen


def test_an_empty_circle_asks_without_it(make_app):  # noqa: F811
    app = make_app([["Hello, sir."]])
    notes = []
    app.on_note = notes.append
    app.expect_circle()
    app.set_circle("   ")
    app.ask("what's this?")
    assert notes[-1] == "nothing readable in the circle" and app._area is None


def test_drawing_on_the_layer(qt):  # noqa: ARG001
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    from orion.ui.circle import CircleLayer

    layer = CircleLayer()
    picked = []
    layer.picked.connect(picked.append)
    layer.start()
    QApplication.processEvents()
    assert layer.isVisible()

    def mouse(kind, x, y):
        button = Qt.MouseButton.LeftButton
        buttons = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseButtonRelease else button
        event = QMouseEvent(kind, QPointF(x, y), QPointF(x, y), button, buttons, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(layer, event)

    mouse(QEvent.Type.MouseButtonPress, 100, 100)
    assert layer.finish() is False  # a press is not a circle
    QApplication.processEvents()
    assert not layer.isVisible()

    layer.start()
    QApplication.processEvents()
    mouse(QEvent.Type.MouseButtonPress, 100, 100)
    for x, y in ((200, 90), (210, 160), (110, 170), (100, 105)):
        mouse(QEvent.Type.MouseMove, x, y)
    mouse(QEvent.Type.MouseButtonRelease, 100, 105)
    assert layer.finish() is True
    deadline = time.monotonic() + 2
    while not picked and time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.02)
    assert picked and picked[0].width() > 100 and not layer.isVisible()


# -- pinned and wide cards -------------------------------------------------------------------------


def test_pinned_cards_stay(qt):  # noqa: ARG001
    from orion.ui.cards_view import MAX_CARDS, WIDE, WIDTH, CardStack

    stack = CardStack()
    stack.add(make_card("text", "Formula", ["E = mc^2"]))
    assert stack.toggle_pin(0) and stack.pinned(0)
    for i in range(5):
        stack.add(make_card("text", f"Card {i}", ["text"]))
    titles = [c["title"] for c in stack.cards]
    assert titles == ["Formula", "Card 4", "Card 3", "Card 2"] and len(titles) == MAX_CARDS + 1
    stack.clear()  # Esc: the pinned card stays
    assert [c["title"] for c in stack.cards] == ["Formula"] and stack.isVisible()
    stack.add(make_card("text", "New", ["text"]))
    assert stack.toggle_pin(1) and [c["title"] for c in stack.cards] == ["Formula", "New"]
    assert stack.toggle_pin(0) and not stack.pinned(1)  # unpinned cards follow the pinned ones
    assert [c["title"] for c in stack.cards] == ["New", "Formula"]
    stack.close_card(0)  # the x closes a pinned card too
    assert [c["title"] for c in stack.cards] == ["Formula"]
    stack.toggle_wide(0)
    assert stack.width() == WIDE
    stack.toggle_wide(0)
    assert stack.width() == WIDTH
    stack.clear()
    assert stack.cards == [] and not stack.isVisible()


def test_at_most_three_pinned(qt):  # noqa: ARG001
    from orion.ui.cards_view import MAX_PINNED, CardStack

    stack = CardStack()
    for i in range(MAX_PINNED + 1):
        stack.add(make_card("text", f"Card {i}", ["text"]))
        if i < MAX_PINNED:
            assert stack.toggle_pin(i)  # the new card sits just under the pinned ones
    assert stack.toggle_pin(MAX_PINNED) is False  # the fourth can't be pinned
    assert sum(stack.pinned(i) for i in range(len(stack.cards))) == MAX_PINNED


def test_clicking_the_pin_and_double_clicking(qt):  # noqa: ARG001
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    from orion.ui.cards_view import WIDE, CardStack

    stack = CardStack()
    stack.add(make_card("text", "A card with a long title", ["Some text."]))
    pin = stack._pin_rect(stack._layout[0]).center()

    def click(kind, point):
        b = Qt.MouseButton.LeftButton
        event = QMouseEvent(kind, QPointF(point), QPointF(point), b, b, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(stack, event)

    click(QEvent.Type.MouseButtonPress, pin)
    assert stack.pinned(0)
    click(QEvent.Type.MouseButtonDblClick, stack._layout[0].box.center())
    assert stack.width() == WIDE and stack.pinned(0)
    click(QEvent.Type.MouseButtonPress, stack._layout[0].close.center())
    assert stack.cards == []
