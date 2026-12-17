"""Answer cards on screen: dark glass cards stacked in the top-right corner.

They stay until you close them (the x on each card, Esc, or "Clear cards" in the tray). At most three
are shown; a new card goes on top and the oldest drops off. The window covers only the cards, so it never
blocks the rest of the screen, never takes the keyboard, and is left out of screen capture.

Pin a card (the pin next to the x) to keep it: pinned cards stay at the top, new cards never push them
off, and Esc or "Clear cards" leaves them; only their x closes them. Double-click a card to make it
wider, and again to make it narrow.
Cards are checked data (orion.cards); this only draws their text.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from orion.cards import clean_card
from orion.ui.card_paint import CLOSE, DIM, ICE, CardPainter, Laid
from orion.ui.card_paint import column_widths as _column_widths  # noqa: F401 (kept for older callers)

WIDTH = 380
WIDE = 620  # a card you double-clicked
MAX_CARDS = 3  # cards that aren't pinned
MAX_PINNED = 3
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
        self._pinned: set[int] = set()  # id() of the pinned cards
        self._wide: set[int] = set()
        self._layout: list[Laid] = []

    # -- cards ---------------------------------------------------------------------------------

    def pinned(self, index: int) -> bool:
        return 0 <= index < len(self.cards) and id(self.cards[index]) in self._pinned

    def wide(self, index: int) -> bool:
        return 0 <= index < len(self.cards) and id(self.cards[index]) in self._wide

    def add(self, data) -> None:
        card = clean_card(data)
        if card is None:
            return
        pinned = [c for c in self.cards if id(c) in self._pinned]
        loose = [card] + [c for c in self.cards if id(c) not in self._pinned]
        for dropped in loose[MAX_CARDS:]:
            self._wide.discard(id(dropped))
        self.cards = pinned + loose[:MAX_CARDS]
        self._relayout()

    def toggle_pin(self, index: int) -> bool:
        """Pin or unpin a card. False if it can't be pinned (already MAX_PINNED pinned)."""
        if not 0 <= index < len(self.cards):
            return False
        key = id(self.cards[index])
        if key in self._pinned:
            self._pinned.discard(key)
        elif len(self._pinned) >= MAX_PINNED:
            return False
        else:
            self._pinned.add(key)
        # Pinned cards first, each group in its own order.
        self.cards = [c for c in self.cards if id(c) in self._pinned] + [
            c for c in self.cards if id(c) not in self._pinned
        ]
        loose = [c for c in self.cards if id(c) not in self._pinned]
        for dropped in loose[MAX_CARDS:]:
            self.cards.remove(dropped)
        self._relayout()
        return True

    def toggle_wide(self, index: int) -> None:
        if 0 <= index < len(self.cards):
            key = id(self.cards[index])
            self._wide.symmetric_difference_update({key})
            self._relayout()

    def close_card(self, index: int) -> None:
        if 0 <= index < len(self.cards):
            card = self.cards.pop(index)
            self._pinned.discard(id(card))
            self._wide.discard(id(card))
            self._relayout()

    def clear(self) -> None:
        """Esc or "Clear cards": the pinned cards stay."""
        self.cards = [c for c in self.cards if id(c) in self._pinned]
        self._wide &= {id(c) for c in self.cards}
        self._relayout()

    # -- layout --------------------------------------------------------------------------------

    def _width(self) -> int:
        return WIDE if any(id(c) in self._wide for c in self.cards) else WIDTH

    def _relayout(self) -> None:
        self._layout = []
        if not self.cards:
            self.hide()
            return
        total = self._width()
        top = 0
        for card in self.cards:
            width = WIDE if id(card) in self._wide else WIDTH
            laid = self.painter.layout(card, total - width, top, width, buttons=2)
            self._layout.append(laid)
            top = laid.box.bottom() + 1 + _GAP
        screen = QGuiApplication.primaryScreen().availableGeometry()
        height = min(top - _GAP, screen.height() - 2 * _MARGIN)
        self.setFixedSize(total, max(height, 1))
        self.move(screen.right() - total - _MARGIN, screen.top() + _MARGIN)
        self.show()
        self.update()

    @staticmethod
    def _pin_rect(laid: Laid) -> QRect:
        return laid.close.translated(-CLOSE, 0)

    # -- drawing and clicks --------------------------------------------------------------------

    def paintEvent(self, event) -> None:  # noqa: N802, ARG002 (Qt name)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i, laid in enumerate(self._layout):
            self.painter.paint(p, laid)
            self._paint_pin(p, self._pin_rect(laid), self.pinned(i))

    @staticmethod
    def _paint_pin(p: QPainter, rect: QRect, on: bool) -> None:
        """A drawing pin: a round head and a short point, filled when the card is pinned."""
        r = QRectF(rect).adjusted(6, 4, -6, -8)
        head = QRectF(r.center().x() - 4, r.top(), 8, 8)
        color = ICE if on else DIM
        p.setPen(QPen(color, 1.6))
        p.setBrush(color if on else Qt.BrushStyle.NoBrush)
        p.drawEllipse(head)
        p.drawLine(QPointF(head.center().x(), head.bottom()), QPointF(head.center().x(), r.bottom() + 3))
        p.setBrush(Qt.BrushStyle.NoBrush)

    def _hit(self, point) -> tuple[str, int]:
        for i, laid in enumerate(self._layout):
            if laid.close.adjusted(-4, -6, 4, 6).contains(point):
                return "close", i
            if self._pin_rect(laid).adjusted(-4, -6, 0, 6).contains(point):
                return "pin", i
            if laid.box.contains(point):
                return "card", i
        return "", -1

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt name)
        what, i = self._hit(event.position().toPoint())
        if what == "close":
            self.close_card(i)
        elif what == "pin":
            self.toggle_pin(i)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 (Qt name)
        what, i = self._hit(event.position().toPoint())
        if what == "card":
            self.toggle_wide(i)
