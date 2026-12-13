"""The tray icon (next to the clock), its menu, and ORION's status panel.

Clicking the tray icon opens the panel: what ORION is doing, the internet switch, Quiet mode, voice ID,
where speech recognition runs, waiting reminders and saved routines. The menu has the common switches.
Using the tray needs someone at the PC's mouse, so its switches count as yours (like typing).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap, QRadialGradient
from PySide6.QtWidgets import QLabel, QMenu, QPlainTextEdit, QSystemTrayIcon, QVBoxLayout, QWidget


@dataclass
class TrayActions:
    """What the tray can do; the app fills these in."""

    status: Callable[[], str] = lambda: "ORION is running."
    toggle_orb: Callable[[], None] = lambda: None
    toggle_quiet: Callable[[], None] = lambda: None
    toggle_internet: Callable[[], None] = lambda: None
    toggle_cursor_mode: Callable[[], None] = lambda: None
    self_check: Callable[[], None] = lambda: None
    show_debug: Callable[[], None] = lambda: None
    open_output: Callable[[], None] = lambda: None
    google_sign_in: Callable[[], None] = lambda: None
    clear_cards: Callable[[], None] = lambda: None
    open_desk: Callable[[], None] = lambda: None
    open_memory: Callable[[], None] = lambda: None
    toggle_hands_free: Callable[[], None] = lambda: None
    quit: Callable[[], None] = lambda: None
    states: dict[str, Callable[[], bool]] = field(default_factory=dict)  # "quiet", "internet", "orb", "cursor"


def orb_icon(size: int = 64) -> QIcon:
    """ORION's icon: a small glowing ice-blue sphere, drawn on the fly (no image files)."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    centre = QPointF(size / 2, size / 2)
    glow = QRadialGradient(centre, size / 2)
    glow.setColorAt(0.0, QColor(235, 245, 255, 255))
    glow.setColorAt(0.35, QColor(120, 185, 240, 255))
    glow.setColorAt(0.8, QColor(40, 90, 160, 200))
    glow.setColorAt(1.0, QColor(20, 40, 80, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(glow)
    p.drawEllipse(centre, size / 2 - 1, size / 2 - 1)
    p.end()
    return QIcon(pix)


class StatusPanel(QWidget):
    """A small window with ORION's current state; refreshes every second while open."""

    def __init__(self, status: Callable[[], str]) -> None:
        super().__init__(None)
        self._status = status
        self.setWindowTitle("ORION")
        self.setWindowIcon(orb_icon())
        self.resize(460, 420)
        self.setStyleSheet("background: #0b1018; color: #dbe9f7;")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        heading = QLabel("ORION")
        heading.setStyleSheet("color: #8fc4f0; font-size: 18px; font-weight: bold; letter-spacing: 3px;")
        layout.addWidget(heading)
        self.text = QPlainTextEdit(self)
        self.text.setReadOnly(True)
        font = QFont()
        font.setFamilies(["Cascadia Mono", "Consolas"])
        font.setPointSize(10)
        self.text.setFont(font)
        self.text.setStyleSheet("background: #060a10; border: 1px solid #23415f; padding: 6px;")
        layout.addWidget(self.text)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._timer.start(1000)

    def refresh(self) -> None:
        if self.isVisible():
            text = self._status()
            if text != self.text.toPlainText():
                self.text.setPlainText(text)

    def toggle(self) -> None:
        if self.isVisible():
            self.hide()
            return
        self.show()
        self.raise_()
        self.activateWindow()
        self.refresh()


class Tray:
    def __init__(self, actions: TrayActions) -> None:
        self.actions = actions
        self.panel = StatusPanel(actions.status)
        self.icon = QSystemTrayIcon(orb_icon())
        self.icon.setToolTip("ORION")
        self.menu = QMenu()
        self.menu.setStyleSheet(
            "QMenu { background: #0b1018; color: #dbe9f7; border: 1px solid #23415f; }"
            "QMenu::item:selected { background: #1d3a57; }"
        )
        self._checks: dict[str, QAction] = {}
        self._add("Open ORION panel", self.panel.toggle)
        self._add("The Desk", actions.open_desk)
        self._add("My memory and diary", actions.open_memory)
        self.menu.addSeparator()
        self._add("Show the orb", actions.toggle_orb, check="orb")
        self._add("Orb follows my cursor", actions.toggle_cursor_mode, check="cursor")
        self._add("Quiet mode", actions.toggle_quiet, check="quiet")
        self._add('Hands-free (say "Orion")', actions.toggle_hands_free, check="hands_free")
        self._add("Internet", actions.toggle_internet, check="internet")
        self.menu.addSeparator()
        self._add("What ORION sees", actions.show_debug)
        self._add("Self-check", actions.self_check)
        self._add("Clear cards", actions.clear_cards)
        self._add("Open ORION's documents folder", actions.open_output)
        self._add("Connect Google (sign in again)", actions.google_sign_in)
        self.menu.addSeparator()
        self._add("Quit ORION", actions.quit)
        self.menu.aboutToShow.connect(self._sync)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._clicked)

    def _add(self, label: str, fn: Callable[[], None], check: str = "") -> QAction:
        action = QAction(label, self.menu)
        if check:
            action.setCheckable(True)
            self._checks[check] = action
        action.triggered.connect(lambda _checked=False: fn())
        self.menu.addAction(action)
        return action

    def _sync(self) -> None:
        """Tick marks show the real state each time the menu opens."""
        for name, action in self._checks.items():
            getter = self.actions.states.get(name)
            if getter is not None:
                action.setChecked(bool(getter()))

    def _clicked(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:  # a left click
            self.panel.toggle()

    def show(self) -> None:
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.icon.show()

    def hide(self) -> None:
        self.icon.hide()
        self.panel.hide()
