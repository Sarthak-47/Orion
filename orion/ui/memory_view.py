"""The memory viewer: everything ORION remembers about you (edit or forget any of it) and the diary.

Opened with Ctrl+Alt+M, the tray, or "open my memory". All text is shown as plain text (never as rich
text or HTML), and every change is made by the main process with the same rules as "remember that ...".
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

_STYLE = (
    "QWidget { background: #0b1018; color: #dbe9f7; font-family: 'Segoe UI'; font-size: 13px; }"
    "QListWidget, QPlainTextEdit { background: #0f1724; border: 1px solid #23415f; border-radius: 6px; }"
    "QListWidget::item { padding: 6px; } QListWidget::item:selected { background: #1d3a57; }"
    "QPushButton { background: #16263a; border: 1px solid #2c5378; border-radius: 6px; padding: 6px 14px; }"
    "QPushButton:hover { background: #1d3a57; }"
    "QTabBar::tab { background: #0f1724; padding: 8px 16px; border: 1px solid #23415f; }"
    "QTabBar::tab:selected { background: #1d3a57; }"
)


def diary_text(pages: list[dict]) -> str:
    if not pages:
        return "No diary pages yet. A page is written for each day you talk to ORION."
    out = []
    for page in pages:
        n = int(page.get("requests", 0))
        out.append(f"{page.get('day', '')}  ({n} request{'s' if n != 1 else ''})\n{page.get('text', '')}")
    return "\n\n".join(out)


class MemoryWindow(QWidget):
    def __init__(
        self,
        on_forget: Callable[[int], None] = lambda _id: None,
        on_edit: Callable[[int, str], None] = lambda _id, _text: None,
        on_refresh: Callable[[], None] = lambda: None,
    ) -> None:
        super().__init__(None)
        self.setWindowTitle("ORION memory")
        self.setStyleSheet(_STYLE)
        self.resize(620, 560)
        self._on_forget, self._on_edit = on_forget, on_edit
        self.facts: list[dict] = []
        tabs = QTabWidget()
        known = QWidget()
        lay = QVBoxLayout(known)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Search memories")
        self.filter.textChanged.connect(self._fill)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        buttons = QHBoxLayout()
        for label, fn in (("Edit", self._edit), ("Forget", self._forget), ("Refresh", on_refresh)):
            b = QPushButton(label)
            b.clicked.connect(lambda _c=False, f=fn: f())
            buttons.addWidget(b)
        buttons.addStretch(1)
        lay.addWidget(self.filter)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.note)
        lay.addLayout(buttons)
        self.diary = QPlainTextEdit()
        self.diary.setReadOnly(True)
        tabs.addTab(known, "What I know")
        tabs.addTab(self.diary, "Diary")
        outer = QVBoxLayout(self)
        outer.addWidget(tabs)

    def show_data(self, data: dict) -> None:
        if not isinstance(data, dict):
            return
        self.facts = [
            {"id": int(f["id"]), "text": str(f["text"])[:300], "kind": str(f.get("kind", ""))}
            for f in (data.get("facts") or [])
            if isinstance(f, dict) and "id" in f and "text" in f
        ]
        self.note.setText(str(data.get("note") or f"{len(self.facts)} things remembered. Only you can see this."))
        self.diary.setPlainText(diary_text([p for p in (data.get("diary") or []) if isinstance(p, dict)]))
        self._fill()
        if not self.isVisible():
            self.show()
            self.raise_()
            self.activateWindow()

    def _fill(self) -> None:
        words = self.filter.text().lower().split()
        self.list.clear()
        for fact in self.facts:
            if all(w in fact["text"].lower() for w in words):
                item = QListWidgetItem(("Preference: " if fact["kind"] == "preference" else "") + fact["text"])
                item.setData(Qt.ItemDataRole.UserRole, fact["id"])
                self.list.addItem(item)

    def _selected(self) -> dict | None:
        item = self.list.currentItem()
        if item is None:
            return None
        fact_id = item.data(Qt.ItemDataRole.UserRole)
        return next((f for f in self.facts if f["id"] == fact_id), None)

    def _forget(self) -> None:
        fact = self._selected()
        if fact is None:
            return
        sure = QMessageBox.question(
            self, "Forget this?", f"Forget: {fact['text']}\n\nIt is also removed from past conversations and backups."
        )
        if sure == QMessageBox.StandardButton.Yes:
            self._on_forget(fact["id"])

    def _edit(self) -> None:
        fact = self._selected()
        if fact is None:
            return
        text, ok = QInputDialog.getText(self, "Edit memory", "What should ORION remember?", text=fact["text"])
        if ok and text.strip() and text.strip() != fact["text"]:
            self._on_edit(fact["id"], text.strip())

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt name)
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(event)
