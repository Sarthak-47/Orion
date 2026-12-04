"""Ask about an area (Ctrl+Alt+P): drag a box on screen; ORION reads the text inside it.

The screen dims, you drag a rectangle (Esc cancels), the overlay disappears, and that part of the
screen is read with Windows' built-in OCR. The text is then attached to your next question.
Pictures without text can't be understood yet (that needs a vision model, maybe later).
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

MIN_SIZE = 12  # a click without dragging is not a selection


class AreaPicker(QWidget):
    """A dimmed full-screen overlay to drag a rectangle on."""

    picked = Signal(QRect)  # in physical screen pixels (what a screenshot uses)
    cancelled = Signal()

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self._start: QPoint | None = None
        self._end: QPoint | None = None
        self._font = QFont("Segoe UI", 14)

    def open(self) -> None:
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        self._screen = screen
        self.setGeometry(screen.geometry())
        self._start = self._end = None
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt name)
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            self.cancelled.emit()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._start = self._end = event.position().toPoint()
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._start is not None:
            self._end = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._start is None:
            return
        rect = QRect(self._start, event.position().toPoint()).normalized()
        self.hide()
        if rect.width() < MIN_SIZE or rect.height() < MIN_SIZE:
            self.cancelled.emit()
            return
        # Qt works in scaled ("logical") pixels; screenshots use real pixels.
        ratio = self._screen.devicePixelRatio()
        origin = self._screen.geometry().topLeft()
        physical = QRect(
            int((origin.x() + rect.x()) * ratio),
            int((origin.y() + rect.y()) * ratio),
            int(rect.width() * ratio),
            int(rect.height() * ratio),
        )
        # Let the overlay disappear from the screen before the screenshot is taken.
        QTimer.singleShot(150, lambda: self.picked.emit(physical))

    def paintEvent(self, event) -> None:  # noqa: N802, ARG002
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(5, 10, 20, 110))
        p.setPen(QColor(220, 235, 255))
        p.setFont(self._font)
        p.drawText(
            self.rect().adjusted(0, 40, 0, 0),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
            "Drag a box around what you want to ask about  ·  Esc to cancel",
        )
        if self._start is not None and self._end is not None:
            box = QRect(self._start, self._end).normalized()
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            p.fillRect(box, Qt.GlobalColor.transparent)  # the selected part shows undimmed
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            p.setPen(QPen(QColor(130, 195, 255), 2))
            p.drawRect(box)
        p.end()


def read_area(rect: QRect, ocr: Callable | None = None, grab: Callable | None = None) -> str:
    """Text inside this rectangle of the screen (physical pixels), read with Windows OCR."""
    from orion.tools.screen import ocr_text

    if grab is None:
        from PIL import ImageGrab

        def grab(box):
            return ImageGrab.grab(bbox=box, all_screens=True)

    box = (rect.x(), rect.y(), rect.x() + rect.width(), rect.y() + rect.height())
    return (ocr or ocr_text)(grab(box)).strip()
