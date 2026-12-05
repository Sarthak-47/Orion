"""The "What ORION sees" panel (Ctrl+Alt+F12): what the brain got for the last request, and how fast."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QLabel, QPlainTextEdit, QVBoxLayout, QWidget

from orion.conversation import Trace
from orion.trace_view import format_trace


class DebugPanel(QWidget):
    def __init__(self, latest: Callable[[], Trace | str | None]) -> None:
        super().__init__(None)
        self._latest = latest
        self._shown_text = ""
        self.setWindowTitle("What ORION sees")
        self.resize(780, 640)
        self.setStyleSheet("background: #0b1018; color: #dbe9f7;")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 12)
        hint = QLabel("The exact input the brain got for your last request. Ctrl+Alt+F12 closes this window.")
        hint.setStyleSheet("color: #8fb3d6;")
        layout.addWidget(hint)
        self.text = QPlainTextEdit(self)
        self.text.setReadOnly(True)
        font = QFont()
        font.setFamilies(["Cascadia Mono", "Consolas", "Courier New"])
        font.setPointSize(10)
        self.text.setFont(font)
        self.text.setStyleSheet("background: #060a10; border: 1px solid #23415f; padding: 6px;")
        layout.addWidget(self.text)
        # Timings (first audio) arrive a moment after the reply text, so refresh while open.
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._timer.start(1000)

    def refresh(self) -> None:
        if not self.isVisible():
            return
        latest = self._latest()
        # Text already formatted (from ORION's main process), or a Trace to format here.
        text = latest if isinstance(latest, str) and latest else format_trace(latest or None)
        if text != self._shown_text:
            self._shown_text = text
            self.text.setPlainText(text)

    def toggle(self) -> None:
        if self.isVisible():
            self.hide()
            return
        self._shown_text = ""
        self.show()
        self.raise_()
        self.activateWindow()
        self.refresh()
