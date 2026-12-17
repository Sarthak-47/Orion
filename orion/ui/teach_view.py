"""The 3D model window and the quiz window (Phase 7b). They only draw checked data (orion.teach)."""

from __future__ import annotations

import math
from collections.abc import Callable

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from orion.teach import clean_scene, project, rotate

_STYLE = (
    "QWidget { background: #0b1018; color: #dbe9f7; font-family: 'Segoe UI'; font-size: 13px; }"
    "QPushButton { background: #16263a; border: 1px solid #2c5378; border-radius: 6px; padding: 8px 12px;"
    " text-align: left; }"
    "QPushButton:hover { background: #1d3a57; }"
    "QPushButton[mark='right'] { background: #17402c; border-color: #4fbf7f; }"
    "QPushButton[mark='wrong'] { background: #47202a; border-color: #d0626f; }"
    "QLabel#title { font-size: 16px; font-weight: 600; } QLabel#dim { color: #8aa0b8; font-size: 12px; }"
)
ATOM_COLOURS = {
    "H": QColor(235, 240, 245),
    "C": QColor(110, 120, 135),
    "O": QColor(240, 90, 90),
    "N": QColor(110, 150, 255),
    "S": QColor(240, 210, 80),
}
ATOM_SIZE = {"H": 9, "C": 14, "O": 14, "N": 14, "S": 16}


def _window(widget: QWidget, title: str) -> None:
    widget.setWindowTitle(title)
    widget.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
    widget.setStyleSheet(_STYLE)


class ModelWindow(QWidget):
    SIZE = 420

    def __init__(self) -> None:
        super().__init__(None)
        _window(self, "ORION: 3D model")
        self.setFixedSize(self.SIZE, self.SIZE + 30)
        self.model: dict | None = None
        self.yaw, self.pitch = 0.6, 0.35
        self._drag: QPointF | None = None
        self._spin = QTimer(self)
        self._spin.timeout.connect(self._turn)

    def show_model(self, data) -> None:
        model = clean_scene("model", data)
        if model is None:
            return
        self.model = model
        self.setWindowTitle(f"ORION: {model['title']}")
        self._spin.start(33)
        self.show()
        self.raise_()

    def _turn(self) -> None:
        if self._drag is None:
            self.yaw += 0.012
        self.update()

    def mousePressEvent(self, event) -> None:
        self._drag = event.position()

    def mouseMoveEvent(self, event) -> None:
        if self._drag is not None:
            d = event.position() - self._drag
            self.yaw += d.x() * 0.01
            self.pitch = max(-1.5, min(1.5, self.pitch + d.y() * 0.01))
            self._drag = event.position()
            self.update()

    def mouseReleaseEvent(self, _event) -> None:
        self._drag = None

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()

    def closeEvent(self, event) -> None:
        self._spin.stop()
        super().closeEvent(event)

    def paintEvent(self, _event) -> None:
        if self.model is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(11, 16, 24))
        size = self.SIZE
        flat = [project(rotate(pt, self.yaw, self.pitch), size) for pt in self.model["points"]]
        atoms = self.model["atoms"]
        # Lines, far ones dimmer; double and triple bonds drawn side by side.
        for a, b, order in sorted(self.model["edges"], key=lambda e: flat[e[0]][2] + flat[e[1]][2]):
            (x1, y1, d1), (x2, y2, d2) = flat[a], flat[b]
            depth = (d1 + d2) / 2
            alpha = int(110 + 120 * (depth + 1) / 2)
            p.setPen(QPen(QColor(120, 200, 255, max(60, min(255, alpha))), 2.2 if atoms else 1.6))
            length = math.hypot(x2 - x1, y2 - y1) or 1
            nx, ny = -(y2 - y1) / length * 3.5, (x2 - x1) / length * 3.5
            for k in range(order):
                off = k - (order - 1) / 2
                p.drawLine(QPointF(x1 + nx * off, y1 + ny * off), QPointF(x2 + nx * off, y2 + ny * off))
        if atoms:
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            for i in sorted(range(len(flat)), key=lambda i: flat[i][2]):
                x, y, depth = flat[i]
                element = atoms[i] if i < len(atoms) else ""
                r = ATOM_SIZE.get(element, 12) * (1 + 0.25 * depth)
                p.setPen(QPen(QColor(8, 16, 26), 1))
                p.setBrush(ATOM_COLOURS.get(element, QColor(200, 160, 255)))
                p.drawEllipse(QPointF(x, y), r, r)
                p.setPen(QColor(8, 16, 26))
                p.drawText(int(x - r), int(y - r), int(2 * r), int(2 * r), Qt.AlignmentFlag.AlignCenter, element)
        p.setPen(QColor(138, 160, 184))
        p.setFont(QFont("Segoe UI", 10))
        p.drawText(12, size + 18, f"{self.model['title']}  ·  drag to turn, Esc to close")
        p.end()


class QuizWindow(QWidget):
    def __init__(self, on_answer: Callable[[int, int], None], on_retry: Callable[[], None] = lambda: None) -> None:
        super().__init__(None)
        _window(self, "ORION: quiz")
        self.on_retry = on_retry
        self.setFixedWidth(460)
        self.on_answer = on_answer
        self.quiz: dict | None = None
        self.index = 0
        self.score = 0
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 16, 18, 16)
        self.title = QLabel()
        self.title.setObjectName("title")
        self.progress = QLabel()
        self.progress.setObjectName("dim")
        self.question = QLabel()
        self.question.setWordWrap(True)
        self.question.setFont(QFont("Segoe UI", 12))
        for label in (self.title, self.progress, self.question):
            label.setTextFormat(Qt.TextFormat.PlainText)
            box.addWidget(label)
        self.options_box = QVBoxLayout()
        box.addLayout(self.options_box)
        row = QHBoxLayout()
        row.addStretch(1)
        self.retry = QPushButton("Retry the ones I missed")
        self.retry.setAutoDefault(False)
        self.retry.clicked.connect(self._retry)
        self.retry.hide()
        row.addWidget(self.retry)
        self.next = QPushButton("Next question")
        self.next.setAutoDefault(False)
        self.next.clicked.connect(self._next)
        row.addWidget(self.next)
        box.addLayout(row)
        self.buttons: list[QPushButton] = []
        self._choice = -1

    def show_quiz(self, data) -> None:
        quiz = clean_scene("quiz", data)
        if quiz is None:
            return
        self.quiz, self.index, self.score = quiz, 0, 0
        self.title.setText(quiz["title"])
        self._question()
        self.show()
        self.raise_()

    def _question(self) -> None:
        assert self.quiz is not None
        q = self.quiz["questions"][self.index]
        self.progress.setText(f"Question {self.index + 1} of {len(self.quiz['questions'])}  ·  score {self.score}")
        self.question.setText(q["q"])
        for b in self.buttons:
            b.deleteLater()
        self.buttons = []
        for i, option in enumerate(q["options"]):
            b = QPushButton(f"{'ABCD'[i]}.  {option}")
            b.setAutoDefault(False)
            b.clicked.connect(lambda _c=False, i=i: self._chosen(i))
            self.options_box.addWidget(b)
            self.buttons.append(b)
        self.next.hide()
        self.retry.hide()
        self.adjustSize()

    def _chosen(self, option: int) -> None:
        self._choice = option
        for b in self.buttons:
            b.setEnabled(False)
        self.on_answer(self.index, option)

    def mark(self, result) -> None:
        """ORION's answer to a click: which option was right."""
        if not isinstance(result, dict) or self.quiz is None or result.get("question") != self.index:
            return
        answer = result.get("answer")
        if isinstance(answer, int) and 0 <= answer < len(self.buttons):
            self.buttons[answer].setProperty("mark", "right")
        if not result.get("right") and 0 <= self._choice < len(self.buttons):
            self.buttons[self._choice].setProperty("mark", "wrong")
        for b in self.buttons:
            b.style().unpolish(b)
            b.style().polish(b)
        self.score = int(result.get("score", self.score))
        self.progress.setText(f"Question {self.index + 1} of {len(self.quiz['questions'])}  ·  score {self.score}")
        done = bool(result.get("done"))
        self.next.setText("Close" if done else "Next question")
        self.next.show()
        missed = int(result.get("missed", 0) or 0)
        if done and missed:
            self.retry.setText("Retry the one I missed" if missed == 1 else f"Retry the {missed} I missed")
            self.retry.show()

    def _next(self) -> None:
        if self.quiz is None or self.index + 1 >= len(self.quiz["questions"]):
            self.close()
            return
        self.index += 1
        self._question()

    def _retry(self) -> None:
        self.retry.hide()
        self.on_retry()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
