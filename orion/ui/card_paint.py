"""Laying out and drawing one card (text, lists, tables, bar charts, timelines) with QPainter.

Shared by the card stack (cards_view.py) and the Desk (desk_view.py). Cards are checked data
(orion.cards); this only draws their text and numbers, never anything a card could run.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen

PAD = 14
CLOSE = 22
FIRST_COLUMN = 104
BAR_LABEL = 92
BAR_VALUE = 58
BAR_HEIGHT = 10
TIME_COLUMN = 72

BG = QColor(12, 18, 30, 225)
EDGE = QColor(120, 190, 255, 70)
TITLE = QColor(225, 240, 255)
TEXT = QColor(190, 205, 225)
DIM = QColor(130, 150, 175)
ICE = QColor(78, 150, 215)
TRACK = QColor(40, 60, 85, 200)
NOW = QColor(150, 215, 255)
LINE = QColor(70, 110, 150)


def _font(px: int, bold: bool = False) -> QFont:
    font = QFont()
    font.setFamilies(["Segoe UI"])
    font.setPixelSize(px)
    font.setBold(bold)
    return font


def column_widths(columns: int, inner: int) -> list[int]:
    """The first column (a time) is narrow, the second (what) gets most of the rest."""
    if columns <= 1:
        return [inner]
    rest = inner - FIRST_COLUMN
    weights = [3] + [2] * (columns - 2)
    return [FIRST_COLUMN] + [rest * w // sum(weights) for w in weights]


def value_text(value: float, unit: str) -> str:
    shown = f"{value:.0f}" if abs(value) >= 10 or value == int(value) else f"{value:.1f}"
    return f"{shown}{unit}" if unit in ("%", "°", "°C") else f"{shown} {unit}".strip()


@dataclass
class Laid:
    box: QRect
    close: QRect
    parts: list[tuple[str, QRect, str]] = field(default_factory=list)


class CardPainter:
    def __init__(self) -> None:
        self.fonts = {
            "title": _font(14, bold=True),
            "body": _font(13),
            "cell0": _font(13),
            "small": _font(12),
            "bar_label": _font(12),
            "bar_value": _font(12),
            "tl_time": _font(12),
            "tl_text": _font(13),
        }
        self.colors = {
            "title": TITLE,
            "body": TEXT,
            "cell0": DIM,
            "small": DIM,
            "bar_label": TEXT,
            "bar_value": DIM,
            "tl_time": DIM,
            "tl_text": TEXT,
        }
        self.fm = {name: QFontMetrics(font) for name, font in self.fonts.items()}

    def _wrapped(self, font: str, text: str, width: int) -> int:
        return self.fm[font].boundingRect(QRect(0, 0, width, 10_000), Qt.TextFlag.TextWordWrap, text).height()

    def layout(self, card: dict, left: int, top: int, width: int, closable: bool = True) -> Laid:
        inner = width - 2 * PAD
        x0 = left + PAD
        y = top + PAD
        parts: list[tuple[str, QRect, str]] = []
        title_w = inner - (CLOSE if closable else 0)
        h = self._wrapped("title", card["title"], title_w)
        parts.append(("title", QRect(x0, y, title_w, h), card["title"]))
        y += h + 8
        for line in card["lines"]:
            h = self._wrapped("body", line, inner)
            parts.append(("body", QRect(x0, y, inner, h), line))
            y += h + 4
        if card["rows"]:
            widths = column_widths(max(len(row) for row in card["rows"]), inner)
            row_h = self.fm["body"].height()
            for row in card["rows"]:
                x = x0
                for i, cell in enumerate(row):
                    w = widths[i]
                    text = self.fm["body"].elidedText(cell, Qt.TextElideMode.ElideRight, w - 8)
                    parts.append(("cell0" if i == 0 else "body", QRect(x, y, w - 8, row_h), text))
                    x += w
                y += row_h + 5
        if card["kind"] == "chart":
            y = self._chart(card, x0, y, inner, parts)
        elif card["kind"] == "timeline":
            y = self._timeline(card, x0, y, inner, parts)
        if card["note"]:
            h = self._wrapped("small", card["note"], inner)
            y += 2
            parts.append(("small", QRect(x0, y, inner, h), card["note"]))
            y += h + 4
        box = QRect(left, top, width, y - top + PAD - 4)
        close = QRect(left + width - PAD - CLOSE + 6, top + PAD - 4, CLOSE, CLOSE) if closable else QRect()
        return Laid(box, close, parts)

    def _chart(self, card: dict, x0: int, y: int, inner: int, parts) -> int:
        row_h = max(self.fm["bar_label"].height(), BAR_HEIGHT) + 4
        track = inner - BAR_LABEL - BAR_VALUE
        for label, value in card["bars"]:
            text = self.fm["bar_label"].elidedText(label, Qt.TextElideMode.ElideRight, BAR_LABEL - 8)
            parts.append(("bar_label", QRect(x0, y, BAR_LABEL - 8, row_h), text))
            share = max(0.0, min(1.0, value / card["top"]))
            bar_y = y + (row_h - BAR_HEIGHT) // 2
            parts.append(("bar", QRect(x0 + BAR_LABEL, bar_y, track, BAR_HEIGHT), f"{share:.4f}"))
            parts.append(
                (
                    "bar_value",
                    QRect(x0 + BAR_LABEL + track + 8, y, BAR_VALUE - 8, row_h),
                    value_text(value, card["unit"]),
                )
            )
            y += row_h + 4
        return y

    def _timeline(self, card: dict, x0: int, y: int, inner: int, parts) -> int:
        text_x = x0 + TIME_COLUMN + 18
        text_w = inner - TIME_COLUMN - 18
        first_y = y
        for when, what, state in card["items"]:
            h = max(self._wrapped("tl_text", what, text_w), self.fm["tl_time"].height())
            parts.append(("tl_time", QRect(x0, y, TIME_COLUMN, h), when))
            parts.append(("tl_dot", QRect(x0 + TIME_COLUMN + 4, y + 4, 9, 9), state or "next"))
            parts.append(("tl_text", QRect(text_x, y, text_w, h), what))
            y += h + 8
        if len(card["items"]) > 1:
            parts.insert(
                -3 * len(card["items"]), ("tl_line", QRect(x0 + TIME_COLUMN + 8, first_y + 8, 1, y - first_y - 20), "")
            )
        return y

    def paint(self, p: QPainter, laid: Laid, closable: bool = True) -> None:
        p.setPen(QPen(EDGE, 1))
        p.setBrush(BG)
        p.drawRoundedRect(QRectF(laid.box).adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)
        for kind, rect, text in laid.parts:
            if kind == "bar":
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(TRACK)
                p.drawRoundedRect(QRectF(rect), 4, 4)
                filled = QRectF(rect)
                filled.setWidth(max(2.0, rect.width() * float(text)))
                p.setBrush(ICE)
                p.drawRoundedRect(filled, 4, 4)
                continue
            if kind == "tl_line":
                p.setPen(QPen(LINE, 2))
                p.drawLine(rect.topLeft(), rect.bottomLeft())
                continue
            if kind == "tl_dot":
                color = {"now": NOW, "done": DIM}.get(text, ICE)
                p.setPen(QPen(color, 1.5))
                p.setBrush(color if text != "done" else Qt.BrushStyle.NoBrush)
                p.drawEllipse(QRectF(rect))
                continue
            p.setFont(self.fonts[kind])
            color = self.colors[kind]
            p.setPen(color)
            align = int(Qt.TextFlag.TextWordWrap)
            if kind == "bar_value":
                align |= int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            elif kind == "bar_label":
                align |= int(Qt.AlignmentFlag.AlignVCenter)
            p.drawText(rect, align, text)
        if closable and not laid.close.isNull():
            p.setPen(QPen(DIM, 1.6))
            c = QRectF(laid.close).adjusted(7, 7, -7, -7)
            p.drawLine(c.topLeft(), c.bottomRight())
            p.drawLine(c.topRight(), c.bottomLeft())
