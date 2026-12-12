"""The Desk window: your day as cards in columns (timeline, mail, reminders, weather, the PC, memory).

A normal window you open (Ctrl+Alt+D, the tray, or "open the desk") and close (Esc or the x). While it
is open it asks for fresh numbers every minute. It draws checked card data only (orion.cards).
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter
from PySide6.QtWidgets import QWidget

from orion.cards import clean_card
from orion.ui.card_paint import CardPainter, Laid

COLUMN = 380
GAP = 14
HEADER = 58
REFRESH_MS = 60_000
_BG = QColor(6, 10, 18)
_HEAD = QColor(225, 240, 255)
_DIM = QColor(130, 150, 175)


def columns_for(width: int) -> int:
    return max(1, min(3, (width - GAP) // (COLUMN + GAP)))


def place(heights: list[int], columns: int) -> list[tuple[int, int]]:
    """(column, top) for each card: each goes into the shortest column so far."""
    tops = [0] * columns
    out = []
    for h in heights:
        col = tops.index(min(tops))
        out.append((col, tops[col]))
        tops[col] += h + GAP
    return out


class DeskWindow(QWidget):
    def __init__(self, on_refresh: Callable[[], None] = lambda: None) -> None:
        super().__init__(None)
        self.setWindowTitle("ORION Desk")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, False)
        self.painter = CardPainter()
        self.data: dict = {"title": "ORION Desk", "updated": "", "cards": []}
        self.cards: list[dict] = []
        self._laid: list[Laid] = []
        self._on_refresh = on_refresh
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh)
        self._head = QFont()
        self._head.setFamilies(["Segoe UI"])
        self._head.setPixelSize(20)
        self._head.setBold(True)
        self._small = QFont()
        self._small.setFamilies(["Segoe UI"])
        self._small.setPixelSize(12)
        screen = QGuiApplication.primaryScreen().availableGeometry()
        width = min(screen.width() - 80, 3 * COLUMN + 4 * GAP)
        self.resize(width, min(screen.height() - 80, 760))

    def show_data(self, data: dict) -> None:
        if not isinstance(data, dict):
            return
        self.data = {"title": str(data.get("title", "ORION Desk"))[:60], "updated": str(data.get("updated", ""))[:60]}
        self.cards = [c for c in (clean_card(c) for c in (data.get("cards") or [])[:12]) if c]
        self._relayout()
        if not self.isVisible():
            self.show()
            self.raise_()
            self.activateWindow()
        self._timer.start(REFRESH_MS)

    def _refresh(self) -> None:
        if self.isVisible():
            self._on_refresh()
        else:
            self._timer.stop()

    def _relayout(self) -> None:
        cols = columns_for(self.width())
        width = (self.width() - (cols + 1) * GAP) // cols
        heights = [self.painter.layout(c, 0, 0, width, closable=False).box.height() for c in self.cards]
        self._laid = [
            self.painter.layout(card, GAP + col * (width + GAP), HEADER + top, width, closable=False)
            for card, (col, top) in zip(self.cards, place(heights, cols), strict=True)
        ]
        self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt name)
        super().resizeEvent(event)
        self._relayout()

    def paintEvent(self, event) -> None:  # noqa: N802, ARG002 (Qt name)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), _BG)
        p.setFont(self._head)
        p.setPen(_HEAD)
        p.drawText(GAP + 4, 34, self.data.get("title", "ORION Desk"))
        p.setFont(self._small)
        p.setPen(_DIM)
        p.drawText(GAP + 4, 50, f"{self.data.get('updated', '')}  ·  updates every minute  ·  Esc to close")
        for laid in self._laid:
            self.painter.paint(p, laid, closable=False)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt name)
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt name)
        self._timer.stop()
        super().hideEvent(event)
