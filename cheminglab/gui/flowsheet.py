"""Flowsheet canvas: a schematic of the single column; parts are clickable."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QGraphicsScene, QGraphicsView


LINE = QColor("#000000")
STREAM = QColor("#000080")
FILL = QColor("#c0c0c0")
FILL_HI = QColor("#b9c6e6")
ENERGY = QColor("#a00000")
CALC = QColor("#0000c0")        # calculated values (same convention as the pages)
INPUT = QColor("#000000")       # user inputs


class FlowsheetView(QGraphicsView):
    clicked = Signal(str)   # 'feed' | 'column' | 'condenser' | 'reboiler' | 'distillate' | 'bottoms'

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.Antialiasing)
        self.setBackgroundBrush(QBrush(QColor("#ffffff")))
        self.setMinimumWidth(330)
        self.n_stages, self.feed_stage, self.condenser = 20, 10, "total"
        self.labels: dict[str, list[str]] = {}
        self.selected = ""
        self.redraw()

    # ---------------------------------------------------------------- API
    def set_column(self, n_stages, feed_stage, condenser):
        self.n_stages, self.feed_stage, self.condenser = n_stages, feed_stage, condenser
        self.redraw()

    def set_labels(self, labels: dict[str, list[str]]):
        self.labels = labels
        self.redraw()

    def select(self, key: str):
        self.selected = key
        self.redraw()

    # ------------------------------------------------------------- events
    def mousePressEvent(self, ev):
        item = self.itemAt(ev.position().toPoint())
        while item is not None and item.data(0) is None:
            item = item.parentItem()
        if item is not None and item.data(0):
            self.clicked.emit(item.data(0))
        super().mousePressEvent(ev)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.fitInView(self.scene().itemsBoundingRect().adjusted(-10, -10, 10, 10),
                       Qt.KeepAspectRatio)

    # ------------------------------------------------------------ drawing
    def _tag(self, item, key):
        item.setData(0, key)
        item.setCursor(Qt.PointingHandCursor)
        return item

    def _arrow(self, pts, key, color=STREAM, width=1.6):
        sc = self.scene()
        path = QPainterPath(QPointF(*pts[0]))
        for p in pts[1:]:
            path.lineTo(QPointF(*p))
        pen = QPen(color, width + (1.2 if key == self.selected else 0))
        self._tag(sc.addPath(path, pen), key)
        # arrow head
        (x0, y0), (x1, y1) = pts[-2], pts[-1]
        dx, dy = x1 - x0, y1 - y0
        ln = max((dx * dx + dy * dy) ** 0.5, 1e-9)
        ux, uy = dx / ln, dy / ln
        s = 8
        head = QPolygonF([QPointF(x1, y1),
                          QPointF(x1 - s * ux + s * 0.45 * uy, y1 - s * uy - s * 0.45 * ux),
                          QPointF(x1 - s * ux - s * 0.45 * uy, y1 - s * uy + s * 0.45 * ux)])
        self._tag(sc.addPolygon(head, QPen(color), QBrush(color)), key)

    def _text(self, x, y, text, key=None, bold=False, size=9, color=LINE, align="left"):
        f = QFont("DejaVu Sans", size)
        f.setBold(bold)
        t = self.scene().addSimpleText(text, f)
        t.setBrush(QBrush(color))
        br = t.boundingRect()
        if align == "center":
            x -= br.width() / 2
        elif align == "right":
            x -= br.width()
        t.setPos(x, y)
        if key:
            self._tag(t, key)
        return t

    def _block(self, x, y, lines, key, align="left", color=None):
        for i, s in enumerate(lines):
            self._text(x, y + 13 * i, s, key=key, size=8, color=color or CALC, align=align)

    def redraw(self):
        sc = self.scene()
        sc.clear()
        N, fs = self.n_stages, self.feed_stage
        sel = self.selected

        # column shell
        cx0, cx1, top, bot = 140.0, 190.0, 90.0, 430.0
        fill = FILL_HI if sel == "column" else FILL
        shell = QPainterPath()
        shell.addRoundedRect(QRectF(cx0, top, cx1 - cx0, bot - top), 22, 22)
        self._tag(sc.addPath(shell, QPen(LINE, 2 if sel == "column" else 1.4), QBrush(fill)),
                  "column")
        n_trays = max(N - 2, 1)
        shown = min(n_trays, 24)
        t0, t1 = top + 26, bot - 26
        for k in range(shown):
            yy = t0 + (t1 - t0) * (k + 0.5) / shown
            if k % 2 == 0:
                ln = sc.addLine(cx0, yy, cx1 - 12, yy, QPen(QColor("#505050"), 1))
            else:
                ln = sc.addLine(cx0 + 12, yy, cx1, yy, QPen(QColor("#505050"), 1))
            self._tag(ln, "column")
        self._text((cx0 + cx1) / 2, bot + 6, "T-101", "column", bold=True, align="center")
        self._text((cx0 + cx1) / 2, bot + 20, f"{N} stages", "column", size=8,
                   align="center")
        sizing = self.labels.get("column", [])                     # sizing (blue)
        for k, line in enumerate(sizing):       # left of the column foot, clear of pipes
            self._text(cx0 - 6, bot - 14 * (len(sizing) - k), line, "column", size=8,
                       color=CALC, align="right")

        # condenser + reflux drum
        cond_c = QPointF(250, 42)
        r = 17
        fillc = FILL_HI if sel == "condenser" else FILL
        self._tag(sc.addEllipse(cond_c.x() - r, cond_c.y() - r, 2 * r, 2 * r,
                                QPen(LINE, 1.4), QBrush(fillc)), "condenser")
        self._text(cond_c.x(), cond_c.y() - 7, "C", "condenser", bold=True, align="center")
        self._arrow([(165, top), (165, 42), (cond_c.x() - r, 42)], "column")
        drum = QPainterPath()
        drum.addRoundedRect(QRectF(226, 86, 48, 20), 9, 9)
        self._tag(sc.addPath(drum, QPen(LINE, 1.4), QBrush(fillc)), "condenser")
        self._tag(sc.addLine(cond_c.x(), cond_c.y() + r, 250, 86, QPen(STREAM, 1.6)),
                  "condenser")
        self._arrow([(238, 106), (238, 118), (cx1, 118)], "condenser")   # reflux
        if self.condenser == "total":
            self._arrow([(274, 96), (330, 96)], "distillate")
        else:
            self._arrow([(cond_c.x() + r, 42), (330, 42)], "distillate")
        dy = 96 if self.condenser == "total" else 42
        self._text(336, dy - 8, "D", "distillate", bold=True, size=11)
        self._text(cond_c.x() - 24, cond_c.y() - 30,
                   "Total cond." if self.condenser == "total" else "Partial cond.",
                   "condenser", size=8, align="right")

        # reboiler
        reb_c = QPointF(250, 480)
        fillr = FILL_HI if sel == "reboiler" else FILL
        self._tag(sc.addEllipse(reb_c.x() - r, reb_c.y() - r, 2 * r, 2 * r,
                                QPen(LINE, 1.4), QBrush(fillr)), "reboiler")
        self._text(reb_c.x(), reb_c.y() - 7, "R", "reboiler", bold=True, align="center")
        self._arrow([(165, bot), (165, 480), (reb_c.x() - r, 480)], "column")
        self._arrow([(reb_c.x(), reb_c.y() - r), (reb_c.x(), 402), (cx1, 402)], "reboiler")
        self._arrow([(reb_c.x() + r, 480), (330, 480)], "bottoms")
        self._text(336, 472, "B", "bottoms", bold=True, size=11)

        # feed
        frac = (fs - 1.5) / max(N - 2, 1)
        fy = t0 + (t1 - t0) * min(max(frac, 0.0), 1.0)
        self._arrow([(40, fy), (cx0, fy)], "feed")
        self._text(18, fy - 9, "F", "feed", bold=True, size=11)
        self._text(cx0 - 6, fy + 4, f"stage {fs}", "feed", size=8, align="right")

        # energy streams
        self._text(cond_c.x() + 20, cond_c.y() - 2, "Qc", "condenser", size=8, color=ENERGY)
        self._text(reb_c.x() + 20, reb_c.y() + 6, "Qr", "reboiler", size=8, color=ENERGY)

        # result labels
        lb = self.labels
        if "feed" in lb:
            self._block(8, fy + 10, lb["feed"], "feed", color=INPUT)
        if "distillate" in lb:
            self._block(296, dy + 8, lb["distillate"], "distillate")
        if "bottoms" in lb:
            self._block(296, 498, lb["bottoms"], "bottoms")
        if "condenser" in lb:
            self._block(274, 2, lb["condenser"], "condenser")
        if "reboiler" in lb:
            self._block(268, 502, lb["reboiler"], "reboiler", align="right")

        sc.setSceneRect(sc.itemsBoundingRect().adjusted(-10, -10, 10, 10))
        self.fitInView(sc.sceneRect(), Qt.KeepAspectRatio)
