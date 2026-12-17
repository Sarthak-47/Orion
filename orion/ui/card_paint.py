"""Laying out and drawing one card (text, lists, tables, bar charts, timelines, plots, diagrams, maps).

Shared by the card stack (cards_view.py) and the Desk (desk_view.py). Cards are checked data
(orion.cards); this only draws their text and numbers, never anything a card could run.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPolygonF

PAD = 14
CLOSE = 22
FIRST_COLUMN = 104
BAR_LABEL = 92
BAR_VALUE = 58
BAR_HEIGHT = 10
TIME_COLUMN = 72
PLOT_HEIGHT = 170
MAP_HEIGHT = 190
BOX_HEIGHT = 30
ROW_GAP = 26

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
    card: dict = field(default_factory=dict)


def nice_step(span: float, lines: int = 4) -> float:
    """A round grid step (1, 2 or 5 times a power of ten) giving about `lines` lines over `span`."""
    if span <= 0:
        return 1.0
    raw = span / lines
    power = 10 ** math.floor(math.log10(raw))
    return next(m * power for m in (1, 2, 5, 10) if m * power >= raw)


def plot_range(points: list) -> tuple[float, float, float, float]:
    """x and y limits for a plot; very tall spikes (like 1/x near 0) are cut off rather than squashing the rest."""
    xs = [x for x, _y in points]
    ys = sorted(y for _x, y in points if y is not None)
    lo, hi = ys[int(len(ys) * 0.04)], ys[min(len(ys) - 1, int(len(ys) * 0.96))]
    if hi - lo < 1e-9:
        lo, hi = lo - 1, hi + 1
    pad = (hi - lo) * 0.12
    return min(xs), max(xs), lo - pad, hi + pad


def diagram_spots(card: dict, x0: int, y0: int, inner: int) -> list[QRectF]:
    """Where each box goes: rows top to bottom, each row's boxes centred."""
    per_row: dict[int, list[int]] = {}
    for i, (_label, _col, row) in enumerate(card["boxes"]):
        per_row.setdefault(row, []).append(i)
    widest = max(len(v) for v in per_row.values())
    box_w = min(170.0, (inner - 14 * (widest - 1)) / widest)
    rows = sorted(per_row)
    spots: list[QRectF] = [QRectF()] * len(card["boxes"])
    for r_index, row in enumerate(rows):
        members = sorted(per_row[row], key=lambda i: card["boxes"][i][1])
        total = len(members) * box_w + 14 * (len(members) - 1)
        left = x0 + (inner - total) / 2
        for k, i in enumerate(members):
            spots[i] = QRectF(left + k * (box_w + 14), y0 + r_index * (BOX_HEIGHT + ROW_GAP), box_w, BOX_HEIGHT)
    return spots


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

    def layout(self, card: dict, left: int, top: int, width: int, closable: bool = True, buttons: int = 1) -> Laid:
        inner = width - 2 * PAD
        x0 = left + PAD
        y = top + PAD
        parts: list[tuple[str, QRect, str]] = []
        title_w = inner - (CLOSE * buttons if closable else 0)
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
        elif card["kind"] == "plot":
            parts.append(("plot", QRect(x0, y, inner, PLOT_HEIGHT), ""))
            y += PLOT_HEIGHT + 6
        elif card["kind"] == "diagram":
            rows = len({b[2] for b in card["boxes"]})
            h = rows * BOX_HEIGHT + (rows - 1) * ROW_GAP + 4
            parts.append(("diagram", QRect(x0, y, inner, h), ""))
            y += h + 8
        elif card["kind"] == "map":
            parts.append(("map", QRect(x0, y, inner, MAP_HEIGHT), ""))
            y += MAP_HEIGHT + 6
        if card["note"]:
            h = self._wrapped("small", card["note"], inner)
            y += 2
            parts.append(("small", QRect(x0, y, inner, h), card["note"]))
            y += h + 4
        box = QRect(left, top, width, y - top + PAD - 4)
        close = QRect(left + width - PAD - CLOSE + 6, top + PAD - 4, CLOSE, CLOSE) if closable else QRect()
        return Laid(box, close, parts, card)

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
            if kind == "plot":
                self._paint_plot(p, laid.card, QRectF(rect))
                continue
            if kind == "diagram":
                self._paint_diagram(p, laid.card, rect)
                continue
            if kind == "map":
                self._paint_map(p, laid.card, QRectF(rect))
                continue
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

    # -- plots, diagrams and maps ------------------------------------------------------------

    def _grid_label(self, p: QPainter, at: QPointF, text: str, right: bool = False) -> None:
        p.setFont(self.fonts["small"])
        p.setPen(DIM)
        w = self.fm["small"].horizontalAdvance(text)
        p.drawText(QPointF(at.x() - (w if right else 0), at.y()), text)

    def _paint_plot(self, p: QPainter, card: dict, area: QRectF) -> None:
        points = card["points"]
        x_lo, x_hi, y_lo, y_hi = plot_range(points)
        box = area.adjusted(34, 4, -6, -16)

        def at(x: float, y: float) -> QPointF:
            return QPointF(
                box.left() + (x - x_lo) / (x_hi - x_lo or 1) * box.width(),
                box.bottom() - (y - y_lo) / (y_hi - y_lo or 1) * box.height(),
            )

        p.setPen(QPen(TRACK, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(box)
        for axis_lo, axis_hi, vertical in ((x_lo, x_hi, True), (y_lo, y_hi, False)):
            step = nice_step(axis_hi - axis_lo)
            v = math.ceil(axis_lo / step) * step
            while v <= axis_hi + 1e-9:
                label = f"{v:g}"
                if vertical:
                    q = at(v, y_lo)
                    p.setPen(QPen(TRACK, 1))
                    p.drawLine(QPointF(q.x(), box.top()), QPointF(q.x(), box.bottom()))
                    self._grid_label(p, QPointF(q.x() - 6, box.bottom() + 13), label)
                else:
                    q = at(x_lo, v)
                    p.setPen(QPen(TRACK, 1))
                    p.drawLine(QPointF(box.left(), q.y()), QPointF(box.right(), q.y()))
                    self._grid_label(p, QPointF(box.left() - 4, q.y() + 4), label, right=True)
                v += step
        p.setPen(QPen(LINE, 1.4))
        if x_lo <= 0 <= x_hi:
            p.drawLine(at(0, y_lo), at(0, y_hi))
        if y_lo <= 0 <= y_hi:
            p.drawLine(at(x_lo, 0), at(x_hi, 0))
        p.save()
        p.setClipRect(box)
        p.setPen(QPen(NOW, 2))
        path = QPainterPath()
        drawing = False
        span = y_hi - y_lo
        for x, y in points:
            if y is None or y < y_lo - 3 * span or y > y_hi + 3 * span:
                drawing = False  # a gap (or a spike off the chart): lift the pen
                continue
            if drawing:
                path.lineTo(at(x, y))
            else:
                path.moveTo(at(x, y))
                drawing = True
        p.drawPath(path)
        p.restore()
        for x, y, label in card["marks"]:
            if x_lo <= x <= x_hi and y_lo <= y <= y_hi:
                q = at(x, y)
                p.setPen(QPen(TITLE, 1.2))
                p.setBrush(ICE)
                p.drawEllipse(q, 4, 4)
                self._grid_label(p, q + QPointF(5, -6), label)

    def _paint_diagram(self, p: QPainter, card: dict, area: QRect) -> None:
        spots = diagram_spots(card, area.left(), area.top(), area.width())
        for a, b, label in card["arrows"]:
            ra, rb = spots[a], spots[b]
            if rb.top() > ra.bottom():  # downwards: bottom middle to top middle
                start, end = QPointF(ra.center().x(), ra.bottom()), QPointF(rb.center().x(), rb.top())
                path = QPainterPath(start)
                mid = (start.y() + end.y()) / 2
                path.cubicTo(QPointF(start.x(), mid), QPointF(end.x(), mid), end)
                tip, back = end, QPointF(end.x(), end.y() - 1)
            else:  # back up or sideways: around the right-hand side
                start, end = QPointF(ra.right(), ra.center().y()), QPointF(rb.right(), rb.center().y())
                bulge = max(start.x(), end.x()) + 26
                path = QPainterPath(start)
                path.cubicTo(QPointF(bulge, start.y()), QPointF(bulge, end.y()), end)
                tip, back = end, QPointF(end.x() + 1, end.y())
            p.setPen(QPen(LINE, 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            angle = math.atan2(tip.y() - back.y(), tip.x() - back.x())
            head = QPolygonF(
                [
                    tip,
                    tip - QPointF(math.cos(angle - 0.45) * 8, math.sin(angle - 0.45) * 8),
                    tip - QPointF(math.cos(angle + 0.45) * 8, math.sin(angle + 0.45) * 8),
                ]
            )
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(LINE)
            p.drawPolygon(head)
            if label:
                mid = path.pointAtPercent(0.5)
                self._grid_label(p, mid + QPointF(5, 4), label)
        p.setFont(self.fonts["small"])
        for (label, _c, _r), rect in zip(card["boxes"], spots, strict=True):
            p.setPen(QPen(ICE, 1.2))
            p.setBrush(QColor(20, 36, 56))
            if label.endswith("?"):  # a question: a decision diamond-ish box
                p.drawRoundedRect(rect, 14, 14)
            else:
                p.drawRoundedRect(rect, 6, 6)
            p.setPen(TITLE)
            text = self.fm["small"].elidedText(label, Qt.TextElideMode.ElideRight, int(rect.width()) - 10)
            p.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), text)

    def _paint_map(self, p: QPainter, card: dict, area: QRectF) -> None:
        places = card["places"]
        lats = [lat for _n, lat, _lo in places]
        lons = [lon for _n, _la, lon in places]
        mid_lat = (min(lats) + max(lats)) / 2
        squash = max(0.2, math.cos(math.radians(mid_lat)))  # a degree of longitude is shorter away from the equator
        span = max(max(lats) - min(lats), (max(lons) - min(lons)) * squash, 2.0) * 1.5
        box = area.adjusted(30, 4, -6, -14)
        scale = min(box.width(), box.height()) / span
        cx, cy = (min(lons) + max(lons)) / 2, mid_lat

        def at(lat: float, lon: float) -> QPointF:
            return QPointF(box.center().x() + (lon - cx) * squash * scale, box.center().y() - (lat - cy) * scale)

        p.setPen(QPen(TRACK, 1))
        p.setBrush(QColor(14, 26, 42))
        p.drawRect(box)
        lat_lo, lat_hi = cy - box.height() / 2 / scale, cy + box.height() / 2 / scale
        lon_lo, lon_hi = cx - box.width() / 2 / scale / squash, cx + box.width() / 2 / scale / squash
        step = nice_step(lat_hi - lat_lo, 3)
        v = math.ceil(lat_lo / step) * step
        while v <= lat_hi:
            y = at(v, cx).y()
            p.setPen(QPen(TRACK, 1, Qt.PenStyle.DotLine))
            p.drawLine(QPointF(box.left(), y), QPointF(box.right(), y))
            self._grid_label(p, QPointF(box.left() - 3, y + 4), f"{abs(v):g}°{'N' if v >= 0 else 'S'}", right=True)
            v += step
        step = nice_step(lon_hi - lon_lo, 4)
        v = math.ceil(lon_lo / step) * step
        while v <= lon_hi:
            x = at(cy, v).x()
            p.setPen(QPen(TRACK, 1, Qt.PenStyle.DotLine))
            p.drawLine(QPointF(x, box.top()), QPointF(x, box.bottom()))
            self._grid_label(p, QPointF(x - 8, box.bottom() + 12), f"{abs(v):g}°{'E' if v >= 0 else 'W'}")
            v += step
        p.setPen(QPen(LINE, 1.6, Qt.PenStyle.DashLine))
        for (_n1, la1, lo1), (_n2, la2, lo2) in zip(places, places[1:], strict=False):
            p.drawLine(at(la1, lo1), at(la2, lo2))
        taken: list[QRectF] = []
        dots = [at(lat, lon) for _n, lat, lon in places]
        for i, q in enumerate(dots):
            p.setPen(QPen(TITLE, 1.4))
            p.setBrush(NOW if i == 0 else ICE)
            p.drawEllipse(q, 5, 5)
        p.setFont(self.fonts["small"])
        p.setPen(TITLE)
        h = self.fm["small"].height()
        for (name, _lat, _lon), q in zip(places, dots, strict=True):
            label = name.split(",")[0]
            w = self.fm["small"].horizontalAdvance(label)
            tries = [(8, -h / 2), (-8 - w, -h / 2), (8, -h - 4), (8, 4), (-8 - w, -h - 4), (-8 - w, 4)]
            spots = [QRectF(q.x() + dx, q.y() + dy, w, h) for dx, dy in tries]
            free = [r for r in spots if box.contains(r) and not any(r.intersects(t) for t in taken)]
            spot = (free or spots)[0]
            taken.append(spot)
            p.drawText(spot, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), label)
