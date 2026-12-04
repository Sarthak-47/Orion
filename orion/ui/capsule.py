"""The status capsule: a dark glass pill at the top of the screen during a conversation.

It drops down when you start talking, shows what ORION is doing (with the tool's icon), what you
said, and ORION's reply as it streams, then folds back up a few seconds after ORION finishes.
Clicks pass through it, and it is left out of screen capture like ORION's other windows.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from orion.ui.capsule_model import WIDTH, CapsuleModel, with_icon  # noqa: F401
from orion.ui.presence import Look


class Capsule(QWidget):
    def __init__(self, model: CapsuleModel, look) -> None:
        super().__init__(None)
        self.model = model
        self._look = look  # () -> Look
        self.setWindowTitle("ORION capsule")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._font = QFont()
        self._font.setFamilies(["Segoe UI", "Segoe UI Emoji"])
        self._font.setPixelSize(15)
        self._small = QFont(self._font)
        self._small.setPixelSize(12)
        self.resize(WIDTH, 60)
        self._slide = 0.0  # 0 = folded up out of sight, 1 = fully down
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(66)  # ~15 fps is plenty for text

    def _tick(self) -> None:
        look = self._look()
        target = 1.0 if self.model.should_show(look) else 0.0
        self._slide += (target - self._slide) * 0.35
        if abs(target - self._slide) < 0.02:
            self._slide = target
        if self._slide <= 0.0:
            if self.isVisible():
                self.hide()
            return
        if not self.isVisible():
            self.show()
        self._layout_and_place(look)
        self.update()

    def _lines(self) -> list[tuple[str, QFont, QColor]]:
        user, reply, activity = self.model.snapshot()
        out = []
        if activity:
            out.append((activity, self._small, QColor(143, 196, 240)))
        if user:
            out.append((f"You: {user}", self._font, QColor(200, 214, 230)))
        if reply:
            out.append((f"ORION: {reply}", self._font, QColor(240, 246, 255)))
        return out or [("Listening…", self._font, QColor(200, 214, 230))]

    def _layout_and_place(self, _look) -> None:
        height = 24
        for text, font, _ in self._lines():
            rect = QFontMetrics(font).boundingRect(0, 0, WIDTH - 70, 2000, Qt.TextFlag.TextWordWrap, text)
            height += rect.height() + 6
        height = min(height, 220)
        screen = QGuiApplication.primaryScreen().availableGeometry()
        x = screen.center().x() - WIDTH // 2
        y = screen.top() + int(-height + (height + 12) * self._slide)  # slides down from the top edge
        self.setGeometry(x, y, WIDTH, height)

    def paintEvent(self, event) -> None:  # noqa: N802, ARG002 (Qt name)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QPen(QColor(120, 175, 230, 150), 1.2))
        p.setBrush(QColor(8, 13, 24, 232))
        p.drawRoundedRect(rect, 18, 18)
        # A small glowing dot: ORION's mini orb, coloured by what it's doing.
        look = self._look()
        colour = {
            Look.LISTENING: QColor(110, 190, 255),
            Look.THINKING: QColor(160, 140, 255),
            Look.SPEAKING: QColor(120, 220, 255),
            Look.ERROR: QColor(255, 90, 90),
            Look.CONFIRM: QColor(255, 180, 70),
        }.get(look, QColor(80, 140, 200))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(colour)
        p.drawEllipse(QPointF(26, 24), 7, 7)
        y = 12.0
        for text, font, col in self._lines():
            p.setFont(font)
            p.setPen(col)
            bounds = QRectF(48, y, self.width() - 66, self.height() - y)
            used = p.boundingRect(bounds, Qt.TextFlag.TextWordWrap, text)
            p.drawText(bounds, Qt.TextFlag.TextWordWrap, text)
            y += used.height() + 6
        p.end()
