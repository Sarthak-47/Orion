"""Answer cards on screen: dark glass cards stacked in the top-right corner.

They stay until you close them (the x on each card, Esc, or "Clear cards" in the tray). At most three
are shown; a new card goes on top and the oldest drops off. The window covers only the cards, so it never
blocks the rest of the screen, never takes the keyboard, and is left out of screen capture.
Cards are checked data (orion.cards); this only draws their text.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QPainter
from PySide6.QtWidgets import QWidget

from orion.cards import clean_card
from orion.ui.card_paint import CardPainter, Laid
from orion.ui.card_paint import column_widths as _column_widths  # noqa: F401 (kept for older callers)

WIDTH = 380
MAX_CARDS = 3
_GAP = 10
_MARGIN = 16


class CardStack(QWidget):
    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowTitle("ORION cards")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.painter = CardPainter()
        self.cards: list[dict] = []
        self._layout: list[Laid] = []

    # -- cards ---------------------------------------------------------------------------------

    def add(self, data) -> None:
        card = clean_card(data)
        if card is None:
            return
        self.cards.insert(0, card)
        del self.cards[MAX_CARDS:]
        self._relayout()

    def close_card(self, index: int) -> None:
        if 0 <= index < len(self.cards):
            del self.cards[index]
            self._relayout()

    def clear(self) -> None:
        self.cards.clear()
        self._relayout()

    # -- layout --------------------------------------------------------------------------------

    def _relayout(self) -> None:
        self._layout = []
        top = 0
        for card in self.cards:
            laid = self.painter.layout(card, 0, top, WIDTH)
            self._layout.append(laid)
            top = laid.box.bottom() + 1 + _GAP
        if not self.cards:
            self.hide()
            return
        screen = QGuiApplication.primaryScreen().availableGeometry()
        height = min(top - _GAP, screen.height() - 2 * _MARGIN)
        self.setFixedSize(WIDTH, max(height, 1))
        self.move(screen.right() - WIDTH - _MARGIN, screen.top() + _MARGIN)
        self.show()
        self.update()

    # -- drawing and clicks --------------------------------------------------------------------

    def paintEvent(self, event) -> None:  # noqa: N802, ARG002 (Qt name)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for laid in self._layout:
            self.painter.paint(p, laid)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt name)
        point = event.position().toPoint()
        for i, laid in enumerate(self._layout):
            if laid.close.adjusted(-6, -6, 6, 6).contains(point):
                self.close_card(i)
                return
