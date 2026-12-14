"""The drawing layer (Phase 7b): outlines and numbers drawn above everything, plus your pen.

One see-through window per screen. It never takes clicks or the keyboard (you click the real
button underneath), except while the pen is on. A small steps panel shows the walkthrough with
Next and Done. Everything is left out of screen capture, like ORION's other windows.
Drawings are checked data (orion.drawing.clean_drawing); this only draws rectangles and text.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from orion.drawing import clean_drawing, to_logical

ICE = QColor(120, 200, 255)
GLOW = QColor(120, 200, 255, 60)
PEN = QColor(255, 196, 107)
_STYLE = (
    "QWidget { background: #0b1018; color: #dbe9f7; font-family: 'Segoe UI'; font-size: 13px; }"
    "QPushButton { background: #16263a; border: 1px solid #2c5378; border-radius: 6px; padding: 5px 14px; }"
    "QPushButton:hover { background: #1d3a57; }"
    "QLabel#title { font-size: 15px; font-weight: 600; } QLabel#now { color: #8fd3ff; font-weight: 600; }"
    "QLabel#dim { color: #8aa0b8; }"
)


def _screens() -> list[tuple[int, int, int, int, float]]:
    out = []
    for s in QGuiApplication.screens():
        g = s.geometry()
        out.append((g.x(), g.y(), g.width(), g.height(), float(s.devicePixelRatio())))
    return out


class _Layer(QWidget):
    """The see-through window over one screen."""

    def __init__(self, screen) -> None:
        super().__init__(None)
        self.setWindowTitle("ORION drawing")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setGeometry(screen.geometry())
        self.marks: list[tuple[QRectF, str, int]] = []
        self.strokes: list[list[QPointF]] = []
        self.pen_on = False
        self.on_escape: Callable[[], None] = lambda: None

    def set_pen(self, on: bool) -> None:
        self.pen_on = on
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, not on)
        self.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, not on)
        self.setCursor(Qt.CursorShape.CrossCursor if on else Qt.CursorShape.ArrowCursor)
        if on or self.marks or self.strokes:
            self.show()
            if on:
                self.activateWindow()
        self.update()

    # -- the pen ---------------------------------------------------------------------------------

    def mousePressEvent(self, event) -> None:
        if self.pen_on:
            self.strokes.append([event.position()])

    def mouseMoveEvent(self, event) -> None:
        if self.pen_on and self.strokes:
            self.strokes[-1].append(event.position())
            self.update()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.on_escape()

    # -- drawing --------------------------------------------------------------------------------

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.pen_on:
            p.fillRect(self.rect(), QColor(0, 0, 0, 1))  # almost invisible, but it catches the mouse
            p.setPen(QPen(QColor(255, 196, 107, 200), 2))
            p.setFont(QFont("Segoe UI", 10))
            p.drawText(QPointF(20, 30), "Pen: draw with the mouse. Esc to wipe it and stop.")
        for rect, label, n in self.marks:
            outer = rect.adjusted(-6, -6, 6, 6)
            p.setPen(QPen(GLOW, 10))
            p.drawRoundedRect(outer, 8, 8)
            p.setPen(QPen(ICE, 2.5))
            p.drawRoundedRect(outer, 8, 8)
            if n:
                bubble = QRectF(outer.left() - 14, outer.top() - 14, 28, 28)
                p.setBrush(ICE)
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(bubble)
                p.setPen(QColor(8, 16, 26))
                p.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
                p.drawText(bubble, Qt.AlignmentFlag.AlignCenter, str(n))
                p.setBrush(Qt.BrushStyle.NoBrush)
            if label:
                p.setFont(QFont("Segoe UI", 10))
                width = p.fontMetrics().horizontalAdvance(label) + 18
                below = outer.bottom() + 8
                if below + 28 > self.height():
                    below = outer.top() - 36
                tag = QRectF(max(4.0, min(outer.left(), self.width() - width - 4)), below, width, 26)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(11, 16, 24, 235))
                p.drawRoundedRect(tag, 6, 6)
                p.setPen(QColor(219, 233, 247))
                p.drawText(tag, Qt.AlignmentFlag.AlignCenter, label)
                p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(PEN, 3.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        for stroke in self.strokes:
            if len(stroke) > 1:
                path = QPainterPath(stroke[0])
                for point in stroke[1:]:
                    path.lineTo(point)
                p.drawPath(path)
        p.end()


class StepPanel(QWidget):
    def __init__(self, on_next: Callable[[], None], on_done: Callable[[], None]) -> None:
        super().__init__(None)
        self.setWindowTitle("ORION: steps")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setStyleSheet(_STYLE)
        self.setFixedWidth(340)
        self._box = QVBoxLayout(self)
        self._box.setContentsMargins(14, 12, 14, 12)
        self._lines = QVBoxLayout()
        self.title = QLabel()
        self.title.setObjectName("title")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self._box.addWidget(self.title)
        self._box.addLayout(self._lines)
        buttons = QHBoxLayout()
        self.next = QPushButton("Next")
        self.done = QPushButton("Done")
        for b in (self.next, self.done):
            b.setAutoDefault(False)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.next.clicked.connect(on_next)
        self.done.clicked.connect(on_done)
        buttons.addStretch(1)
        buttons.addWidget(self.next)
        buttons.addWidget(self.done)
        self._box.addLayout(buttons)

    def show_steps(self, title: str, steps: list[str], current: int) -> None:
        while self._lines.count():
            item = self._lines.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self.title.setText(title or "Steps")
        for i, text in enumerate(steps):
            label = QLabel(text)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setObjectName("now" if i == current else "dim")
            self._lines.addWidget(label)
        self.next.setText("Finish" if current + 1 >= len(steps) else "Next")
        self.adjustSize()
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.move(screen.right() - self.width() - 20, screen.bottom() - self.height() - 20)
        self.show()


class Overlay:
    """Owns one layer per screen and the steps panel."""

    def __init__(self, on_next: Callable[[], None] = lambda: None, on_done: Callable[[], None] = lambda: None) -> None:
        self.layers = [_Layer(s) for s in QGuiApplication.screens()]
        for layer in self.layers:
            layer.on_escape = self.stop_pen
        self.panel = StepPanel(on_next, lambda: (self.clear(), on_done()))
        self._fade = QTimer()
        self._fade.setSingleShot(True)
        self._fade.timeout.connect(self._fade_out)

    def windows(self) -> list:
        return [*self.layers, self.panel]

    def show_drawing(self, data) -> None:
        if data is None:
            self.clear()
            return
        drawing = clean_drawing(data)
        if drawing is None:
            return
        for layer in self.layers:
            layer.marks = []
        screens = _screens()
        for mark in drawing["marks"]:
            placed = to_logical(mark["rect"], screens)
            if placed is None or placed[0] >= len(self.layers):
                continue
            i, (left, top, right, bottom) = placed
            self.layers[i].marks.append((QRectF(left, top, right - left, bottom - top), mark["label"], mark["n"]))
        for layer in self.layers:
            if layer.marks or layer.strokes or layer.pen_on:
                layer.show()
                layer.raise_()
            layer.update()
        if drawing["steps"]:
            self.panel.show_steps(drawing["title"], drawing["steps"], drawing["current"])
        else:
            self.panel.hide()
        self._fade.start(int(drawing["seconds"] * 1000) if not drawing["steps"] else 10 * 60 * 1000)

    def _fade_out(self) -> None:
        for layer in self.layers:
            layer.marks = []
            layer.update()
            if not layer.strokes and not layer.pen_on:
                layer.hide()
        self.panel.hide()

    def clear(self) -> None:
        for layer in self.layers:
            layer.marks, layer.strokes = [], []
            if not layer.pen_on:
                layer.hide()
            layer.update()
        self.panel.hide()

    def toggle_pen(self) -> None:
        if any(layer.pen_on for layer in self.layers):
            self.stop_pen()
            return
        for layer in self.layers:
            layer.set_pen(True)

    def stop_pen(self) -> None:
        for layer in self.layers:
            layer.strokes = []
            layer.set_pen(False)
            if not layer.marks:
                layer.hide()
