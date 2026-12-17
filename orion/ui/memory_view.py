"""The memory viewer: everything ORION remembers about you (edit or forget any of it) and the diary.

Opened with Ctrl+Alt+M, the tray, or "open my memory". All text is shown as plain text (never as rich
text or HTML), and every change is made by the main process with the same rules as "remember that ...".
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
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
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from orion.memory.graph import YOU, Graph, build_graph
from orion.ui.desk_layout import diary_text

_STYLE = (
    "QWidget { background: #0b1018; color: #dbe9f7; font-family: 'Segoe UI'; font-size: 13px; }"
    "QListWidget, QPlainTextEdit { background: #0f1724; border: 1px solid #23415f; border-radius: 6px; }"
    "QListWidget::item { padding: 6px; } QListWidget::item:selected { background: #1d3a57; }"
    "QPushButton { background: #16263a; border: 1px solid #2c5378; border-radius: 6px; padding: 6px 14px; }"
    "QPushButton:hover { background: #1d3a57; }"
    "QTabBar::tab { background: #0f1724; padding: 8px 16px; border: 1px solid #23415f; }"
    "QTabBar::tab:selected { background: #1d3a57; }"
)


class GraphView(QWidget):
    """The people, places and things in your memories, joined to you and to each other. Point at one to see
    the memories behind it; click it to find them in the list."""

    def __init__(self, on_pick: Callable[[str], None] = lambda _name: None) -> None:
        super().__init__()
        self.graph = Graph({}, {})
        self.on_pick = on_pick
        self.setMouseTracking(True)
        self.setMinimumHeight(320)
        self._font = QFont()
        self._font.setFamilies(["Segoe UI"])
        self._font.setPixelSize(12)
        self._small = QFont(self._font)
        self._small.setPixelSize(10)
        self._hover = ""

    def set_facts(self, facts: list[str]) -> None:
        self.graph = build_graph(facts)
        self.update()

    def _point(self, name: str) -> QPointF:
        node = self.graph.nodes[name]
        w, h = self.width(), self.height()
        return QPointF(w / 2 + node.x * (w / 2 - 70), h / 2 + node.y * (h / 2 - 30))

    def _at(self, pos) -> str:
        for name in self.graph.nodes:
            p = self._point(name)
            if (p.x() - pos.x()) ** 2 + (p.y() - pos.y()) ** 2 <= 14**2:
                return name
        return ""

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt name)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(15, 23, 36))
        if len(self.graph.nodes) <= 1:
            p.setPen(QColor(130, 150, 175))
            p.setFont(self._font)
            p.drawText(
                self.rect(), int(Qt.AlignmentFlag.AlignCenter), "No names, places or dates in your memories yet."
            )
            return
        near = {self._hover} | {b if a == self._hover else a for a, b in self.graph.edges if self._hover in (a, b)}
        for (a, b), label in self.graph.edges.items():
            lit = self._hover in (a, b)
            p.setPen(QPen(QColor(120, 190, 255, 200 if lit else 70), 1.6 if lit else 1.0))
            pa, pb = self._point(a), self._point(b)
            p.drawLine(pa, pb)
            if label:
                p.setFont(self._small)
                p.setPen(QColor(150, 175, 205))
                p.drawText((pa + pb) / 2 + QPointF(4, -3), label)
        fm = QFontMetrics(self._font)
        for name, node in self.graph.nodes.items():
            c = self._point(name)
            you = name == YOU
            r = 11 if you else 5 + min(4, len(node.facts))
            dim = bool(self._hover) and name not in near
            fill = QColor(150, 215, 255) if you else QColor(78, 150, 215, 90 if dim else 255)
            p.setPen(QPen(QColor(200, 230, 255, 90 if dim else 220), 1.2))
            p.setBrush(fill)
            p.drawEllipse(c, r, r)
            p.setFont(self._font)
            p.setPen(QColor(225, 240, 255, 110 if dim else 255))
            tw = fm.horizontalAdvance(name)
            p.drawText(QRectF(c.x() - tw / 2 - 2, c.y() + r + 2, tw + 4, fm.height()), name)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt name)
        name = self._at(event.position())
        if name != self._hover:
            self._hover = name
            self.update()
        if name and name != YOU:
            facts = self.graph.nodes[name].facts
            QToolTip.showText(event.globalPosition().toPoint(), "\n".join(f"- {f}" for f in facts[:8]), self)
        else:
            QToolTip.hideText()

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt name)
        name = self._at(event.position())
        if name and name != YOU:
            self.on_pick(name)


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
        self.graph = GraphView(on_pick=self._pick)
        self.tabs = tabs
        tabs.addTab(known, "What I know")
        tabs.addTab(self.graph, "Connections")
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
        self.graph.set_facts([f["text"] for f in self.facts])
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

    def _pick(self, name: str) -> None:
        """A node was clicked: the memories that mention it, in the list."""
        self.filter.setText(name)
        self.tabs.setCurrentIndex(0)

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
