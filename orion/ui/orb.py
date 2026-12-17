"""The ORION orb window and the tap-to-type box (Qt, drawn with QPainter on the CPU: no GPU used).

Qt must own the main thread, so OrbUi.run() runs the window there and ORION's voice loop
in a worker thread. Other threads talk to the window only through Qt signals.
"""

from __future__ import annotations

import math
import signal
import sys
import threading
import time
from collections.abc import Callable

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QCursor, QFont, QGuiApplication, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget

from orion.config import UiConfig
from orion.ui.area import AreaPicker, read_area
from orion.ui.capsule import Capsule
from orion.ui.capsule_model import CapsuleModel
from orion.ui.cards_view import CardStack
from orion.ui.debug_panel import DebugPanel
from orion.ui.orb_math import OrbAnimator
from orion.ui.presence import Look, Presence
from orion.ui.tray import Tray, TrayActions
from orion.ui.winutil import hide_from_capture

_MARGIN = 16
CURSOR_SIZE = 84  # the orb in cursor mode (pixels)
CURSOR_OFFSET = 18  # below and to the right of the pointer, so it never covers what you point at
_RING_ROOM = 1.75  # the orb area is this many orb radii from centre to edge, so rings fit
_PILL_H = 34  # room under the orb for the status pill
_SHADOW = QColor(0, 0, 0)
_WHITE = (255.0, 250.0, 240.0)


def _rgba(rgb: tuple[float, float, float], alpha: float) -> QColor:
    return QColor(int(rgb[0]), int(rgb[1]), int(rgb[2]), max(0, min(255, int(alpha))))


def _mix(a, b, k: float) -> tuple[float, float, float]:
    return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k)


def _mono_font(px: int) -> QFont:
    font = QFont()
    font.setFamilies(["Cascadia Mono", "Consolas", "Courier New"])
    font.setPixelSize(px)
    return font


class OrbWidget(QWidget):
    """The orb, drawn like a small LED matrix: square pixels snapped to a grid around a glowing
    core, with a status pill underneath."""

    def __init__(self, cfg: UiConfig, presence: Presence) -> None:
        super().__init__(None)
        self.presence = presence
        self.anim = OrbAnimator()
        self._frame = None
        self._look = Look.IDLE
        self._caption = ""
        self._last = time.perf_counter()
        self.setWindowTitle("ORION")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool  # no taskbar button
            | Qt.WindowType.WindowTransparentForInput  # clicks pass through to whatever is below
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._cfg = cfg
        self.cursor_mode = False
        self.setFixedSize(cfg.orb_size, cfg.orb_size + _PILL_H)
        self._font = _mono_font(max(10, round(cfg.orb_size / 16)))
        self._place()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._tick)
        self._tick()

    def _place(self) -> None:
        """Always the bottom-right corner, just above the taskbar."""
        screen = QGuiApplication.primaryScreen().availableGeometry()
        w, h = self.width(), self.height()
        self.move(screen.right() - w - _MARGIN, screen.bottom() - h - _MARGIN)

    def set_cursor_mode(self, on: bool) -> None:
        """Cursor mode: a small orb that rides along with the mouse pointer (clicks still pass through)."""
        self.cursor_mode = on
        if on:
            self.setFixedSize(CURSOR_SIZE, CURSOR_SIZE)
            self._follow_cursor()
        else:
            self.setFixedSize(self._cfg.orb_size, self._cfg.orb_size + _PILL_H)
            self._place()

    def _follow_cursor(self) -> None:
        pos = QCursor.pos()
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        x = min(pos.x() + CURSOR_OFFSET, area.right() - self.width())
        y = min(pos.y() + CURSOR_OFFSET, area.bottom() - self.height())
        self.move(max(area.left(), x), max(area.top(), y))

    def _tick(self) -> None:
        now = time.perf_counter()
        if self.cursor_mode:
            self._follow_cursor()
        dt, self._last = now - self._last, now
        look = self.presence.look()
        self._look = look
        self._caption = self.presence.caption(look)
        self._frame = self.anim.step(look, self.presence.level(look), dt, getattr(self.presence, "mood", ""))
        self.update()
        slow = 2 if getattr(self.presence, "low_power", False) else 1  # on battery: half the frames
        interval = self.anim.frame_interval(look) * slow
        if self.cursor_mode:
            interval = min(interval, 1 / 30)  # follow the pointer smoothly
        self._timer.start(int(interval * 1000))

    # -- painting --------------------------------------------------------------

    def paintEvent(self, event) -> None:  # noqa: N802, ARG002 (Qt name)
        f = self._frame
        if f is None:
            return
        p = QPainter(self)
        w = self.width()
        cx = cy = w / 2
        r = cx / _RING_ROOM
        g = max(2, round(r / 19))  # pixel grid cell
        self._paint_glow(p, f, cx, cy, r)
        self._paint_rings(p, f, cx, cy, r, g)
        self._paint_sphere(p, f, cx, cy, r, g)
        self._paint_core(p, f, cx, cy, r, g)
        self._paint_floor(p, f, cx, cy + r * 1.3, r, g)
        if self._caption and not self.cursor_mode:  # in cursor mode the capsule shows what's happening
            self._paint_pill(p, f, cx, w + _PILL_H / 2 - 4)
        p.end()

    @staticmethod
    def _px(p: QPainter, x: float, y: float, side: int, g: int, color: QColor) -> None:
        p.fillRect(int(x // g) * g, int(y // g) * g, side, side, color)

    def _paint_glow(self, p: QPainter, f, cx: float, cy: float, r: float) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        centre = QPointF(cx, cy)
        halo = QRadialGradient(centre, r * 1.4)
        halo.setColorAt(0.0, _rgba(f.color, 38 * f.brightness))
        halo.setColorAt(0.5, _rgba(f.color, 18 * f.brightness))
        halo.setColorAt(1.0, _rgba(f.color, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(halo))
        p.drawEllipse(centre, r * 1.4, r * 1.4)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)

    def _paint_rings(self, p: QPainter, f, cx: float, cy: float, r: float, g: int) -> None:
        for radius, alpha in f.rings:
            rr = radius * r
            n = max(12, int(2 * math.pi * rr / (g * 2)))
            color = _rgba(f.color, 230 * alpha)
            for k in range(n):
                a = 2 * math.pi * k / n
                self._px(p, cx + rr * math.cos(a), cy + rr * math.sin(a), g - 1, g, color)

    def _paint_sphere(self, p: QPainter, f, cx: float, cy: float, r: float, g: int) -> None:
        # Far side first. Near pixels are bigger, brighter, and get a dark edge so they read on white.
        for i in f.depth.argsort():
            d = float(f.depth[i])
            x, y = cx + f.xy[i, 0] * r, cy + f.xy[i, 1] * r
            side = g if d > 0.72 else g - 1
            if d > 0.4:
                _SHADOW.setAlpha(int(70 * d * f.brightness))
                p.fillRect(int(x // g) * g - 1, int(y // g) * g - 1, side + 2, side + 2, _SHADOW)
            color = _mix(f.color, _WHITE, 0.2 * max(0.0, d - 0.75) * 4)
            self._px(p, x, y, side, g, _rgba(color, (18 + 150 * d) * f.brightness))

    def _paint_core(self, p: QPainter, f, cx: float, cy: float, r: float, g: int) -> None:
        rc = r * (0.40 + 0.14 * f.core)
        steps = int(rc // g) + 1
        for j in range(-steps, steps + 1):
            for i in range(-steps, steps + 1):
                dist = math.hypot(i * g, j * g) / rc
                if dist >= 1.0:
                    continue
                k = (1.0 - dist) ** 1.6
                color = _mix(f.color, _WHITE, 0.55 * k)
                p.fillRect(
                    int((cx + i * g) // g) * g,
                    int((cy + j * g) // g) * g,
                    g - 1,
                    g - 1,
                    _rgba(color, 200 * min(1.0, k * f.core * 1.3)),
                )

    def _paint_floor(self, p: QPainter, f, cx: float, y: float, r: float, g: int) -> None:
        # A short glowing line under the orb, wider when there is sound.
        half = r * (0.45 + 0.35 * max(f.bars[-1] if f.bars else 0.0, 0.0))
        n = int(half // (g * 2))
        for k in range(-n, n + 1):
            fade = 1.0 - abs(k) / (n + 1)
            self._px(p, cx + k * g * 2, y, g, g, _rgba(f.color, 200 * fade * fade * f.brightness))

    def _paint_pill(self, p: QPainter, f, cx: float, cy: float) -> None:
        p.setFont(self._font)
        text = self._caption
        text_w = p.fontMetrics().horizontalAdvance(text)
        h = self._font.pixelSize() + 10
        icon_w = 9 * 3 if self._look in (Look.LISTENING, Look.SPEAKING) else 12
        w = 12 + icon_w + 8 + text_w + 14
        rect = QRectF(cx - w / 2, cy - h / 2, w, h)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(_rgba(f.color, 170), 1.2))
        p.setBrush(QColor(6, 10, 20, 225))
        p.drawRoundedRect(rect, 7, 7)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        x0 = rect.left() + 12
        mid = rect.center().y()
        accent = _rgba(f.color, 255)
        if self._look in (Look.LISTENING, Look.SPEAKING):
            for k, level in enumerate(f.bars):
                bar_h = max(2, round(2 + level * (h - 10)))
                p.fillRect(int(x0 + k * 3), int(mid - bar_h / 2), 2, bar_h, accent)
        elif self._look is Look.THINKING:
            for k in range(3):
                lift = 2 * math.sin(f.t * 8 - k * 0.9)
                p.fillRect(int(x0 + k * 4), int(mid - 1 + lift), 3, 3, accent)
        else:
            p.fillRect(int(x0 + 2), int(mid - 2), 4, 4, accent)
        p.setPen(QColor(232, 244, 255, 235))
        p.drawText(QRectF(x0 + icon_w + 8, rect.top(), text_w + 4, h), Qt.AlignmentFlag.AlignVCenter, text)


class TypeBox(QWidget):
    """A small dark box to type to ORION. Enter sends, Esc (or clicking elsewhere) closes it."""

    submitted = Signal(str)

    def __init__(self, orb: QWidget) -> None:
        super().__init__(None)
        self._orb = orb
        self.setWindowTitle("Type to ORION")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText("Type to ORION ...  (Enter sends, Esc closes)")
        self.edit.setStyleSheet(
            "QLineEdit { background: rgba(12, 18, 30, 235); color: #e8f4ff;"
            " border: 1px solid rgba(150, 212, 255, 140); border-radius: 18px;"
            " padding: 8px 16px; font-size: 15px; selection-background-color: #3a6d99; }"
        )
        layout.addWidget(self.edit)
        self.setFixedSize(460, 42)
        self.edit.returnPressed.connect(self._send)

    def open(self) -> None:
        geo = self._orb.geometry()
        screen = QGuiApplication.primaryScreen().availableGeometry()
        left_of_orb = geo.left() - 8 - self.width()
        x = left_of_orb if left_of_orb >= screen.left() else geo.right() + 8
        y = geo.center().y() - self.height() // 2
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()
        _force_foreground(self)
        self.edit.setFocus()

    def _send(self) -> None:
        text = self.edit.text().strip()
        self.edit.clear()
        self.hide()
        if text:
            self.submitted.emit(text)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt name)
        if event.key() == Qt.Key.Key_Escape:
            self.edit.clear()
            self.hide()
        else:
            super().keyPressEvent(event)

    def changeEvent(self, event) -> None:  # noqa: N802 (Qt name)
        # Clicking anywhere else closes the box, like a search popup.
        if event.type() == event.Type.ActivationChange and not self.isActiveWindow() and self.isVisible():
            QTimer.singleShot(150, self._hide_if_inactive)
        super().changeEvent(event)

    def _hide_if_inactive(self) -> None:
        if not self.isActiveWindow():
            self.hide()


def _force_foreground(widget: QWidget) -> None:
    """Bring the box to the front with keyboard focus. Windows normally refuses this to background
    apps, but it allows it right after the app received its own hotkey."""
    if sys.platform != "win32":
        return
    import ctypes

    ctypes.windll.user32.SetForegroundWindow(int(widget.winId()))


class _Bridge(QObject):
    open_type_box = Signal()
    toggle_debug = Signal()
    toggle_orb = Signal()
    toggle_cursor = Signal()
    open_area = Signal()
    show_card = Signal(object)
    show_desk = Signal(object)
    show_memory = Signal(object)
    show_confirm = Signal(object)
    close_confirm = Signal(str)
    show_scene = Signal(str, object)
    toggle_pen = Signal()
    clear_cards = Signal()
    quit = Signal()


class OrbUi:
    """Owns the Qt app. Call run(worker) from the main thread; open_type_box() and quit() from anywhere."""

    def __init__(
        self,
        cfg: UiConfig,
        presence: Presence,
        on_typed: Callable[[str], None],
        latest_trace: Callable[[], object] = lambda: None,
        tray: TrayActions | None = None,
        on_area: Callable[[str], None] = lambda _text: None,
        on_circle: Callable[[str], None] = lambda _text: None,
        on_ui: Callable[..., None] = lambda *_args: None,
    ) -> None:
        self.cfg = cfg
        self.qt = QApplication.instance() or QApplication(sys.argv[:1])
        self.qt.setQuitOnLastWindowClosed(False)
        self.orb = OrbWidget(cfg, presence)
        self.box = TypeBox(self.orb)
        self.box.submitted.connect(on_typed)
        self._bridge = _Bridge()
        self._bridge.open_type_box.connect(self.box.open)
        self._bridge.quit.connect(self.qt.quit)
        self.debug = DebugPanel(latest_trace)
        self._bridge.toggle_debug.connect(self.debug.toggle)
        self.orb_visible = True
        self._bridge.toggle_orb.connect(self._toggle_orb)
        self._bridge.toggle_cursor.connect(lambda: self.orb.set_cursor_mode(not self.orb.cursor_mode))
        if cfg.cursor_mode:
            self.orb.set_cursor_mode(True)
        self.tray = Tray(tray) if tray is not None else None
        # Ask about an area: drag a box; its text is read in the background and handed to on_area.
        self.picker = AreaPicker()
        self._bridge.open_area.connect(self.picker.open)
        self.picker.picked.connect(
            lambda rect: threading.Thread(target=lambda: on_area(read_area(rect)), daemon=True).start()
        )
        # Circle while you talk: a drawing layer shown only while the talk key is held.
        from orion.ui.circle import CircleLayer

        self.circle = CircleLayer() if getattr(cfg, "circle_while_talking", True) else None
        if self.circle is not None:
            self.circle.picked.connect(
                lambda rect: threading.Thread(target=lambda: on_circle(read_area(rect)), daemon=True).start()
            )
        self.capsule_model = CapsuleModel()
        self.capsule = Capsule(self.capsule_model, presence.look) if cfg.capsule else None
        self.cards = CardStack() if getattr(cfg, "cards", True) else None
        if self.cards is not None:
            self._bridge.show_card.connect(self.cards.add)
            self._bridge.clear_cards.connect(self.cards.clear)
        # The Desk and the memory viewer (Phase 5c): normal windows you open and close.
        from orion.ui.desk_view import DeskWindow
        from orion.ui.memory_view import MemoryWindow

        self.desk = DeskWindow(on_refresh=lambda: on_ui("desk_refresh"))
        self.memory_window = MemoryWindow(
            on_forget=lambda fact_id: on_ui("memory_forget", fact_id),
            on_edit=lambda fact_id, text: on_ui("memory_edit", fact_id, text),
            on_refresh=lambda: on_ui("memory_refresh"),
        )
        self._bridge.show_desk.connect(self.desk.show_data)
        self._bridge.show_memory.connect(self.memory_window.show_data)
        # The confirmation card (Phase 6): the only way an email is sent.
        from orion.ui.confirm_view import ConfirmWindow

        self.confirm = ConfirmWindow(
            on_send=lambda card_id, pin: on_ui("confirm_send", card_id, pin),
            on_cancel=lambda card_id: on_ui("confirm_cancel", card_id),
        )
        self._bridge.show_confirm.connect(self.confirm.show_card)
        self._bridge.close_confirm.connect(self.confirm.close_card)
        # Phase 7b: drawing on screen (and your pen), 3D models and quizzes.
        from orion.ui.overlay import Overlay
        from orion.ui.teach_view import ModelWindow, QuizWindow

        self.overlay = Overlay(on_next=lambda: on_ui("draw_next"), on_done=lambda: on_ui("draw_done"))
        self.model_window = ModelWindow()
        self.quiz_window = QuizWindow(
            on_answer=lambda q, o: on_ui("quiz_answer", q, o), on_retry=lambda: on_ui("quiz_retry")
        )
        self._bridge.show_scene.connect(self._scene)
        self._bridge.toggle_pen.connect(self.overlay.toggle_pen)
        self.error: BaseException | None = None

    @property
    def cursor_mode(self) -> bool:
        return self.orb.cursor_mode

    def open_area_picker(self) -> None:
        """Dim the screen and let the user drag a box to ask about. Safe to call from any thread."""
        self._bridge.open_area.emit()

    def toggle_cursor_mode(self) -> None:
        """The orb follows the mouse pointer, or goes back to its corner. Safe to call from any thread."""
        self._bridge.toggle_cursor.emit()

    def _toggle_orb(self) -> None:
        self.orb_visible = not self.orb_visible
        self.orb.setVisible(self.orb_visible)

    def toggle_orb(self) -> None:
        """Show or hide the orb (ORION keeps listening). Safe to call from any thread."""
        self._bridge.toggle_orb.emit()

    def windows(self) -> list:
        """Every ORION window (for hiding them from screen capture)."""
        extra = [self.tray.panel] if self.tray is not None else []
        if self.capsule is not None:
            extra.append(self.capsule)
        if self.cards is not None:
            extra.append(self.cards)
        if self.circle is not None:
            extra.append(self.circle)
        extra += [*self.overlay.windows(), self.model_window, self.quiz_window]
        return [self.orb, self.box, self.debug, self.desk, self.memory_window, self.confirm, *extra]

    def _scene(self, kind: str, data) -> None:
        if kind == "draw":
            self.overlay.show_drawing(data)
        elif kind == "model":
            self.model_window.show_model(data)
        elif kind == "quiz":
            self.quiz_window.show_quiz(data)
        elif kind == "quiz_mark":
            self.quiz_window.mark(data)

    def show_scene(self, kind: str, data) -> None:
        """Safe to call from any thread."""
        self._bridge.show_scene.emit(str(kind), data)

    def toggle_pen(self) -> None:
        self._bridge.toggle_pen.emit()

    def open_type_box(self) -> None:
        self._bridge.open_type_box.emit()

    def start_circle(self) -> None:
        """The talk key went down: you may draw a circle (safe to call from any thread)."""
        if self.circle is not None:
            self.circle.start()

    def finish_circle(self) -> bool:
        """The talk key came up: True if a circle was drawn, and its text is on the way."""
        return self.circle.finish() if self.circle is not None else False

    def show_card(self, card: dict) -> None:
        """Put an answer card on screen (safe to call from any thread)."""
        self._bridge.show_card.emit(card)

    def clear_cards(self) -> None:
        self._bridge.clear_cards.emit()

    def show_desk(self, data: dict) -> None:
        self._bridge.show_desk.emit(data)

    def show_memory(self, data: dict) -> None:
        self._bridge.show_memory.emit(data)

    def show_confirm(self, card: dict) -> None:
        self._bridge.show_confirm.emit(card)

    def close_confirm(self, card_id: str) -> None:
        self._bridge.close_confirm.emit(str(card_id))

    def toggle_debug(self) -> None:
        """Show or hide the "What ORION sees" panel (safe to call from any thread)."""
        self._bridge.toggle_debug.emit()

    def quit(self) -> None:
        self._bridge.quit.emit()

    def run(self, worker: Callable[[], None]) -> None:
        """Show the orb and run `worker` in a thread until either finishes. Re-raises the worker's error."""

        def work() -> None:
            try:
                worker()
            except BaseException as exc:  # handed to the main thread below
                self.error = exc
            finally:
                self.quit()

        # Ctrl+C in the console: Python only sees it while Python code runs, so wake up regularly.
        previous = signal.signal(signal.SIGINT, lambda *_: self.quit())
        keep_alive = QTimer()
        keep_alive.timeout.connect(lambda: None)
        keep_alive.start(200)
        self.orb.show()
        if self.tray is not None:
            self.tray.show()
        if self.cfg.hide_from_capture:
            # Left out of screenshots and screen shares (the orb, the type box and every panel).
            for window in self.windows():
                hide_from_capture(window)
        thread = threading.Thread(target=work, daemon=True, name="orion-loop")
        thread.start()
        try:
            self.qt.exec()
        finally:
            keep_alive.stop()
            signal.signal(signal.SIGINT, previous)
            self.orb.hide()
            self.box.hide()
            self.debug.hide()
            self.desk.hide()
            self.memory_window.hide()
            self.overlay.clear()
            self.overlay.stop_pen()
            self.model_window.hide()
            self.quiz_window.hide()
            if self.capsule is not None:
                self.capsule.hide()
            if self.cards is not None:
                self.cards.hide()
            if self.tray is not None:
                self.tray.hide()
        if self.error is not None and not isinstance(self.error, KeyboardInterrupt):
            raise self.error
