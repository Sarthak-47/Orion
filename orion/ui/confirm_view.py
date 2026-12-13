"""The confirmation card window (Phase 6): the only way an email leaves this PC.

It shows exactly what will be sent, as plain text (never rich text or HTML), with any warnings.
The Send button:
- is never the default button (Enter while typing elsewhere can't press it),
- wakes up only after a short pause, so a click meant for something else can't land on it,
- sends the PIN too, when one is set.
Esc or Cancel throws the card away. A card expires on its own after a few minutes.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

ARM_DELAY_MS = 1200  # the Send button wakes up after this
_STYLE = (
    "QWidget { background: #0b1018; color: #dbe9f7; font-family: 'Segoe UI'; font-size: 13px; }"
    "QPlainTextEdit, QLineEdit { background: #0f1724; border: 1px solid #23415f; border-radius: 6px; padding: 4px; }"
    "QPushButton { background: #16263a; border: 1px solid #2c5378; border-radius: 6px; padding: 7px 18px; }"
    "QPushButton:hover { background: #1d3a57; }"
    "QPushButton#send { background: #1f4f7a; border-color: #4a8cc4; font-weight: 600; }"
    "QPushButton#send:disabled { background: #142233; color: #5d7490; border-color: #23415f; }"
    "QScrollBar:vertical { background: #0f1724; width: 10px; } QScrollBar::handle:vertical { background: #2c5378;"
    " border-radius: 4px; min-height: 24px; } QScrollBar::add-line, QScrollBar::sub-line { height: 0; }"
    "QLabel#title { font-size: 17px; font-weight: 600; }"
    "QLabel#warn { color: #ffc46b; }"
    "QLabel#note { color: #ff8f8f; }"
    "QLabel#dim { color: #8aa0b8; font-size: 12px; }"
)


def _plain(text: str) -> QLabel:
    label = QLabel(str(text))
    label.setTextFormat(Qt.TextFormat.PlainText)  # an email's subject can't become a link or markup
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


class ConfirmWindow(QWidget):
    def __init__(
        self,
        on_send: Callable[[str, str], None] = lambda _id, _pin: None,
        on_cancel: Callable[[str], None] = lambda _id: None,
    ) -> None:
        super().__init__(None)
        self.setWindowTitle("ORION: confirm")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setStyleSheet(_STYLE)
        self.resize(560, 520)
        self._on_send, self._on_cancel = on_send, on_cancel
        self.cards: dict[str, dict] = {}  # waiting cards; the newest is shown
        self.current: str | None = None
        self._left = 0

        self.title = QLabel()
        self.title.setObjectName("title")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.form = QFormLayout()
        self.body = QPlainTextEdit()
        self.body.setReadOnly(True)
        self.warnings = QVBoxLayout()
        self.note = QLabel()
        self.note.setObjectName("note")
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.pin = QLineEdit()
        self.pin.setEchoMode(QLineEdit.EchoMode.Password)
        self.pin.setPlaceholderText("Your PIN")
        self.pin.setMaxLength(8)
        self.timer_label = QLabel()
        self.timer_label.setObjectName("dim")
        self.send = QPushButton("Send")
        self.send.setObjectName("send")
        self.send.setAutoDefault(False)
        self.send.setDefault(False)
        self.send.clicked.connect(self._send)
        cancel = QPushButton("Cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self._cancel)
        buttons = QHBoxLayout()
        buttons.addWidget(self.timer_label, 1)
        buttons.addWidget(cancel)
        buttons.addWidget(self.send)
        lay = QVBoxLayout(self)
        lay.addWidget(self.title)
        lay.addLayout(self.form)
        lay.addWidget(self.body, 1)
        lay.addLayout(self.warnings)
        lay.addWidget(self.note)
        lay.addWidget(self.pin)
        lay.addLayout(buttons)
        self._arm = QTimer(self)
        self._arm.setSingleShot(True)
        self._arm.timeout.connect(lambda: self.send.setEnabled(True))
        self._tick = QTimer(self)
        self._tick.timeout.connect(self._count_down)

    # -- from ORION ---------------------------------------------------------------------------------

    def show_card(self, card: dict) -> None:
        if not isinstance(card, dict) or not card.get("id"):
            return
        self.cards[str(card["id"])] = card
        self._show(str(card["id"]))

    def close_card(self, card_id: str) -> None:
        self.cards.pop(str(card_id), None)
        if self.current == card_id or not card_id:
            self.current = None
            if self.cards:
                self._show(list(self.cards)[-1])
            else:
                self._tick.stop()
                self.hide()

    # -- drawing --------------------------------------------------------------------------------

    def _show(self, card_id: str) -> None:
        card = self.cards[card_id]
        self.current = card_id
        self.title.setText(str(card.get("title", "Confirm?"))[:80])
        while self.form.rowCount():
            self.form.removeRow(0)
        for pair in card.get("fields") or []:
            if isinstance(pair, (list, tuple)) and len(pair) == 2:
                self.form.addRow(_plain(f"{pair[0]}:"), _plain(str(pair[1])[:300]))
        self.body.setPlainText(str(card.get("body", ""))[:8000])
        while self.warnings.count():
            item = self.warnings.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        for text in card.get("warnings") or []:
            warn = _plain(f"Check: {text}")
            warn.setObjectName("warn")
            self.warnings.addWidget(warn)
        self.note.setText(str(card.get("note", "")))
        self.note.setVisible(bool(card.get("note")))
        self.pin.clear()
        self.pin.setVisible(bool(card.get("needs_pin")))
        self.send.setText(str(card.get("action", "Send"))[:20])
        self.send.setEnabled(False)
        self._arm.start(ARM_DELAY_MS)
        self._left = int(card.get("expires_in", 300))
        self._count_down(step=0)
        self._tick.start(1000)
        if not self.isVisible():
            self.show()
        self.raise_()
        self.activateWindow()
        if card.get("needs_pin"):
            self.pin.setFocus()

    def _count_down(self, step: int = 1) -> None:
        self._left = max(0, self._left - step)
        self.timer_label.setText(
            f"Expires in {self._left // 60}:{self._left % 60:02d}. Nothing is sent until you click."
        )
        if self._left == 0 and self.current is not None:
            self._cancel()

    # -- your clicks ------------------------------------------------------------------------------

    def _send(self) -> None:
        if self.current is None or not self.send.isEnabled():
            return
        card = self.cards.get(self.current, {})
        pin = self.pin.text().strip() if card.get("needs_pin") else ""
        if card.get("needs_pin") and not pin:
            self.note.setText("Type your PIN first.")
            self.note.setVisible(True)
            return
        self.send.setEnabled(False)  # one click, one send
        self._on_send(self.current, pin)

    def _cancel(self) -> None:
        if self.current is not None:
            card_id = self.current
            self._on_cancel(card_id)
            self.close_card(card_id)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt name)
        if event.key() == Qt.Key.Key_Escape:
            self._cancel()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt name)
        for card_id in list(self.cards):
            self._on_cancel(card_id)
        self.cards.clear()
        self.current = None
        self._tick.stop()
        super().closeEvent(event)
