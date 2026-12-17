"""Circle while you talk: hold the talk key and draw a loop round something on screen.

While the talk key is held, a see-through layer covers the screen under the mouse. Draw on it with the
mouse button held down and a glowing line follows. When you let go of the talk key the layer goes away,
the box round your line is read with Windows' OCR (like Ctrl+Alt+P), and that text goes with what you
said, as untrusted content. Without a drawing the layer only catches the mouse while you talk.
The layer never takes the keyboard, and it is left out of screen capture.
"""

from __future__ import annotations

import threading

from PySide6.QtCore import QPointF, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

MIN_SIZE = 24  # a stroke smaller than this (a click, a wobble) is not a circle
MARGIN = 6  # read a little outside the line, so letters under it are not cut


def stroke_box(points: list[tuple[float, float]], min_size: int = MIN_SIZE) -> tuple[int, int, int, int] | None:
    """The box (left, top, width, height) round a drawn stroke, or None if it's too small to be a circle."""
    if len(points) < 3:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    left, top, right, bottom = min(xs), min(ys), max(xs), max(ys)
    if right - left < min_size or bottom - top < min_size:
        return None
    return int(left) - MARGIN, int(top) - MARGIN, int(right - left) + 2 * MARGIN, int(bottom - top) + 2 * MARGIN


class CircleLayer(QWidget):
    """A see-through layer for drawing a circle while the talk key is held."""

    picked = Signal(QRect)  # in physical screen pixels (what a screenshot uses)
    _open = Signal()
    _close = Signal()

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowTitle("ORION circle")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self._points: list[QPointF] = []
        self._drawing = False
        self._lock = threading.Lock()
        self._has_stroke = False  # read from the keyboard thread
        self._screen = None
        self._open.connect(self._show)
        self._close.connect(self._finish)

    # -- from any thread ---------------------------------------------------------------------

    def start(self) -> None:
        """The talk key went down."""
        with self._lock:
            self._has_stroke = False
        self._open.emit()

    def finish(self) -> bool:
        """The talk key came up. True if a circle was drawn (its text will be read and sent on)."""
        with self._lock:
            drawn = self._has_stroke
        self._close.emit()
        return drawn

    # -- on the Qt thread --------------------------------------------------------------------

    def _show(self) -> None:
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        self._screen = screen
        self._points = []
        self._drawing = False
        self.setGeometry(screen.geometry())
        self.show()
        self.raise_()
        self.update()

    def _finish(self) -> None:
        box = stroke_box([(p.x(), p.y()) for p in self._points])
        self.hide()
        self._points = []
        self._drawing = False
        if box is None or self._screen is None:
            return
        ratio = self._screen.devicePixelRatio()
        origin = self._screen.geometry().topLeft()
        left, top, width, height = box
        physical = QRect(
            int((origin.x() + max(left, 0)) * ratio),
            int((origin.y() + max(top, 0)) * ratio),
            int(width * ratio),
            int(height * ratio),
        )
        # Let the layer leave the screen before the screenshot is taken.
        QTimer.singleShot(120, lambda: self.picked.emit(physical))

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt name)
        if event.button() == Qt.MouseButton.LeftButton:
            self._points = [event.position()]
            self._drawing = True
            with self._lock:
                self._has_stroke = False
            self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drawing:
            self._points.append(event.position())
            if stroke_box([(p.x(), p.y()) for p in self._points]) is not None:
                with self._lock:
                    self._has_stroke = True
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802, ARG002
        self._drawing = False

    def paintEvent(self, event) -> None:  # noqa: N802, ARG002
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Almost invisible, but not fully: a fully clear window lets the mouse fall through to the app below.
        p.fillRect(self.rect(), QColor(0, 0, 0, 1))
        if len(self._points) > 1:
            path = QPainterPath(self._points[0])
            for point in self._points[1:]:
                path.lineTo(point)
            p.setPen(QPen(QColor(130, 195, 255, 70), 10, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPath(path)
            p.setPen(QPen(QColor(190, 225, 255), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPath(path)
        p.end()


__all__ = ["CircleLayer", "stroke_box"]
