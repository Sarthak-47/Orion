"""The status capsule: a dark glass pill at the top of the screen during a conversation.

It drops down when you start talking, shows what ORION is doing (with the tool's icon), what you
said, and ORION's reply as it streams, then folds back up a few seconds after ORION finishes.
Clicks pass through it, and it is left out of screen capture like ORION's other windows.

Kept smooth and cheap:
- The window has one fixed size and place and is never moved or resized (for a see-through window
  that is the costly part). The pill slides and grows inside it.
- While it slides or grows it draws about 60 times a second; when it is still, it draws nothing
  until the text or ORION's state changes.
- Text is measured once each time it changes, not on every frame.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from orion.ui.capsule_model import WIDTH, CapsuleModel, Glide, with_icon  # noqa: F401
from orion.ui.presence import Look

MAX_HEIGHT = 220
_DROP = 12  # gap between the top of the screen and the pill when it is down
_TEXT_LEFT = 48
_FAST = 16  # ms between frames while moving (about 60 fps)
_IDLE = 80  # ms between checks while still (nothing is drawn unless something changed)

_DOT = {
    Look.LISTENING: QColor(110, 190, 255),
    Look.THINKING: QColor(160, 140, 255),
    Look.SPEAKING: QColor(120, 220, 255),
    Look.ERROR: QColor(255, 90, 90),
    Look.CONFIRM: QColor(255, 180, 70),
}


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
        self._metrics = {id(self._font): QFontMetrics(self._font), id(self._small): QFontMetrics(self._small)}
        self.setFixedSize(WIDTH, MAX_HEIGHT + _DROP)
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.move(screen.center().x() - WIDTH // 2, screen.top())  # once: the window never moves again
        self._slide = Glide(0.0, speed=13.0)  # 0 = folded up out of sight, 1 = fully down
        self._height = Glide(48.0, speed=16.0)
        self._version = -1
        self._lines: list[tuple[str, QFont, QColor, int]] = []
        self._shown_look: Look | None = None
        self._last = time.perf_counter()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._tick)
        self._timer.start(_IDLE)

    # -- layout (only when the text changes) -------------------------------------------------

    def _relayout(self) -> None:
        user, reply, activity = self.model.snapshot()
        wanted = []
        if activity:
            wanted.append((activity, self._small, QColor(143, 196, 240)))
        if user:
            wanted.append((f"You: {user}", self._font, QColor(200, 214, 230)))
        if reply:
            wanted.append((f"ORION: {reply}", self._font, QColor(240, 246, 255)))
        if not wanted:
            wanted = [("Listening…", self._font, QColor(200, 214, 230))]
        width = WIDTH - _TEXT_LEFT - 18
        self._lines = []
        height = 24
        for text, font, colour in wanted:
            rect = self._metrics[id(font)].boundingRect(0, 0, width, 2000, Qt.TextFlag.TextWordWrap, text)
            self._lines.append((text, font, colour, rect.height()))
            height += rect.height() + 6
        self._height.target = float(min(height, MAX_HEIGHT))

    # -- frames ------------------------------------------------------------------------------

    def _tick(self) -> None:
        now = time.perf_counter()
        dt, self._last = now - self._last, now
        look = self._look()
        self._slide.target = 1.0 if self.model.should_show(look) else 0.0
        changed = False
        if self.model.version != self._version:
            self._version = self.model.version
            self._relayout()
            changed = True
        if look != self._shown_look:
            self._shown_look = look
            changed = True
        moving = self._slide.moving or self._height.moving
        self._slide.step(dt)
        self._height.step(dt)
        if self._slide.value <= 0.0 and self._slide.target <= 0.0:
            if self.isVisible():
                self.hide()
        else:
            if not self.isVisible():
                self.show()
            if moving or changed:
                self.update()
        still = not (self._slide.moving or self._height.moving)
        self._timer.start(_IDLE if still else _FAST)

    def paintEvent(self, event) -> None:  # noqa: N802, ARG002 (Qt name)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h = self._height.value
        # Slides down from above the top edge; whatever is above the window is simply not drawn.
        top = -h + (h + _DROP) * self._slide.value
        p.translate(0, top)
        p.setClipRect(QRectF(0, 0, self.width(), h))
        p.setPen(QPen(QColor(120, 175, 230, 150), 1.2))
        p.setBrush(QColor(8, 13, 24, 232))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, h - 1), 18, 18)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_DOT.get(self._shown_look, QColor(80, 140, 200)))
        p.drawEllipse(QPointF(26, 24), 7, 7)
        y = 12.0
        width = self.width() - _TEXT_LEFT - 18
        for text, font, colour, height in self._lines:
            if y >= h:
                break
            p.setFont(font)
            p.setPen(colour)
            p.drawText(QRectF(_TEXT_LEFT, y, width, height), Qt.TextFlag.TextWordWrap, text)
            y += height + 6
        p.end()
