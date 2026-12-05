"""Answer cards on screen: dark glass cards stacked in the top-right corner.

They stay until you close them (the x on each card, Esc, or "Clear cards" in the tray). At most three
are shown; a new card goes on top and the oldest drops off. The window covers only the cards, so it never
blocks the rest of the screen, never takes the keyboard, and is left out of screen capture.
Cards are checked data (orion.cards); this only draws their text.
"""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from orion.cards import clean_card

WIDTH = 380
MAX_CARDS = 3
_GAP = 10
_PAD = 14
_MARGIN = 16
_CLOSE = 22
_FIRST_COLUMN = 104

_BG = QColor(12, 18, 30, 225)
_EDGE = QColor(120, 190, 255, 70)
_TITLE = QColor(225, 240, 255)
_TEXT = QColor(190, 205, 225)
_DIM = QColor(130, 150, 175)


def _column_widths(columns: int, inner: int) -> list[int]:
    """The first column (a time) is narrow, the second (what) gets most of the rest."""
    if columns <= 1:
        return [inner]
    rest = inner - _FIRST_COLUMN
    weights = [3] + [2] * (columns - 2)
    return [_FIRST_COLUMN] + [rest * w // sum(weights) for w in weights]


def _font(px: int, bold: bool = False) -> QFont:
    font = QFont()
    font.setFamilies(["Segoe UI"])
    font.setPixelSize(px)
    font.setBold(bold)
    return font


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
        self._title = _font(14, bold=True)
        self._body = _font(13)
        self._small = _font(12)
        self._fm = {
            "title": QFontMetrics(self._title),
            "body": QFontMetrics(self._body),
            "small": QFontMetrics(self._small),
        }
        self.cards: list[dict] = []
        self._layout: list[tuple[QRect, QRect, list[tuple[str, QRect, str]]]] = []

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

    def _wrapped(self, font: str, text: str, width: int) -> int:
        return self._fm[font].boundingRect(QRect(0, 0, width, 10_000), Qt.TextFlag.TextWordWrap, text).height()

    def _card_parts(self, card: dict, top: int) -> tuple[QRect, QRect, list[tuple[str, QRect, str]]]:
        inner = WIDTH - 2 * _PAD
        y = top + _PAD
        parts: list[tuple[str, QRect, str]] = []
        h = self._wrapped("title", card["title"], inner - _CLOSE)
        parts.append(("title", QRect(_PAD, y, inner - _CLOSE, h), card["title"]))
        y += h + 8
        for line in card["lines"]:
            h = self._wrapped("body", line, inner)
            parts.append(("body", QRect(_PAD, y, inner, h), line))
            y += h + 4
        if card["rows"]:
            widths = _column_widths(max(len(row) for row in card["rows"]), inner)
            for row in card["rows"]:
                x = _PAD
                row_h = self._fm["body"].height()
                for i, cell in enumerate(row):
                    w = widths[i]
                    text = self._fm["body"].elidedText(cell, Qt.TextElideMode.ElideRight, w - 8)
                    parts.append(("cell0" if i == 0 else "body", QRect(x, y, w - 8, row_h), text))
                    x += w
                y += row_h + 5
        if card["note"]:
            h = self._wrapped("small", card["note"], inner)
            y += 2
            parts.append(("small", QRect(_PAD, y, inner, h), card["note"]))
            y += h + 4
        box = QRect(0, top, WIDTH, y - top + _PAD - 4)
        close = QRect(WIDTH - _PAD - _CLOSE + 6, top + _PAD - 4, _CLOSE, _CLOSE)
        return box, close, parts

    def _relayout(self) -> None:
        self._layout = []
        top = 0
        for card in self.cards:
            box, close, parts = self._card_parts(card, top)
            self._layout.append((box, close, parts))
            top = box.bottom() + 1 + _GAP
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
        fonts = {"title": self._title, "body": self._body, "cell0": self._body, "small": self._small}
        colors = {"title": _TITLE, "body": _TEXT, "cell0": _DIM, "small": _DIM}
        for box, close, parts in self._layout:
            p.setPen(QPen(_EDGE, 1))
            p.setBrush(_BG)
            p.drawRoundedRect(QRectF(box).adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)
            for kind, rect, text in parts:
                p.setFont(fonts[kind])
                p.setPen(colors[kind])
                p.drawText(rect, int(Qt.TextFlag.TextWordWrap), text)
            p.setPen(QPen(_DIM, 1.6))
            c = QRectF(close).adjusted(7, 7, -7, -7)
            p.drawLine(c.topLeft(), c.bottomRight())
            p.drawLine(c.topRight(), c.bottomLeft())

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt name)
        point = event.position().toPoint()
        for i, (_box, close, _parts) in enumerate(self._layout):
            if close.adjusted(-6, -6, 6, 6).contains(point):
                self.close_card(i)
                return
