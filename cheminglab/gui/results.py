"""Results page: summary, stream table (F / D / B) and stage-by-stage table."""
from __future__ import annotations

import csv

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QHeaderView, QLabel, QTableWidget, QTableWidgetItem,
    QTabWidget, QVBoxLayout, QWidget,
)

from ..unitops.column import SPEC_KINDS
from .widgets import CALC_COLOR, UnitManager, fmt_num, hint

SECTION_BG = QBrush(QColor("#e4e1db"))
CALC_BRUSH = QBrush(QColor(CALC_COLOR))


def _item(text, left=False, bold=False, section=False, calc=False):
    it = QTableWidgetItem(text)
    if calc:
        it.setForeground(CALC_BRUSH)
    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
    it.setTextAlignment((Qt.AlignLeft if left else Qt.AlignRight) | Qt.AlignVCenter)
    if bold or section:
        f = QFont()
        f.setBold(True)
        it.setFont(f)
    if section:
        it.setBackground(SECTION_BG)
    return it


class ResultsPanel(QWidget):
    def __init__(self, um: UnitManager, parent=None):
        super().__init__(parent)
        self.um = um
        self.result = None
        self.names = []
        self.mw = None
        lay = QVBoxLayout(self)
        self.status = QLabel("No results. Press  ▶ Run  (F5) to solve the column.")
        lay.addWidget(self.status)
        self.tabs = QTabWidget()
        self.summary = self._table()
        self.streams = self._table()
        self.stages = self._table()
        self.tabs.addTab(self.summary, "Summary")
        self.tabs.addTab(self.streams, "Streams")
        self.tabs.addTab(self.stages, "Stages")
        lay.addWidget(self.tabs, 1)
        self.stale = hint("")
        lay.addWidget(self.stale)
        um.changed.connect(lambda _: self.render())

    @staticmethod
    def _table():
        t = QTableWidget()
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectItems)
        t.verticalHeader().setVisible(False)
        t.verticalHeader().setDefaultSectionSize(21)
        t.setAlternatingRowColors(False)
        return t

    def set_result(self, result, names, mw, model_name=""):
        self.result, self.names, self.mw = result, list(names), np.asarray(mw)
        self.model_name = model_name
        self.cond = self.reb = None
        self.stale.setText("")
        self.render()

    def set_sizing(self, sizing):
        self.sizing = sizing
        if self.result is not None:
            self._render_summary()

    def set_exchangers(self, cond, reb):
        self.cond, self.reb = cond, reb
        if self.result is not None:
            self._render_summary()

    def mark_stale(self):
        if self.result is not None:
            self.stale.setText("⚠ Inputs changed since this solution — press Run to update.")

    def clear(self):
        self.result = None
        self.stale.setText("")
        self.status.setText("No results. Press  ▶ Run  (F5) to solve the column.")
        for t in (self.summary, self.streams, self.stages):
            t.clear()
            t.setRowCount(0)
            t.setColumnCount(0)

    # --------------------------------------------------------------- render
    def render(self):
        r = self.result
        if r is None:
            return
        ok = r.converged
        self.status.setText(
            f"<b>Status:</b> <span style='color:{'#006000' if ok else '#a00000'}'>"
            f"{'Converged' if ok else 'Not converged / specs not met'}</span>"
            f" &nbsp; MESH residual {r.mesh_residual:.1e}, {r.iterations} iterations")
        self._render_summary()
        self._render_streams()
        self._render_stages()

    def _fill(self, table, header, rows, stretch_first=True):
        table.clear()
        table.setColumnCount(len(header))
        table.setRowCount(len(rows))
        table.setHorizontalHeaderLabels(header)
        for i, row in enumerate(rows):
            if row and row[0] == "__section__":
                table.setItem(i, 0, _item(row[1], left=True, section=True))
                for j in range(1, len(header)):
                    table.setItem(i, j, _item("", section=True))
                continue
            for j, v in enumerate(row):
                # every value in a results table is calculated -> blue
                table.setItem(i, j, _item(str(v), left=(j == 0), calc=(j > 0)))
        hh = table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        if stretch_first:
            hh.setSectionResizeMode(0, QHeaderView.Stretch)

    def _render_summary(self):
        r, um = self.result, self.um
        u = um.label
        rows = [
            ("__section__", "Column"),
            ("Property method", getattr(self, "model_name", "")),
            ("Number of stages (incl. condenser & reboiler)", str(r.config.n_stages)),
            ("Feed stage", str(r.config.feed_stage)),
            ("Condenser type", r.config.condenser.capitalize()),
            ("Reflux ratio (L/D)", fmt_num(r.R, 6)),
            ("Boil-up ratio (V/B)", fmt_num(r.boilup, 6)),
            (f"Distillate rate [{u('molarflow')}]", um.fmt("molarflow", r.D, 6)),
            (f"Bottoms rate [{u('molarflow')}]", um.fmt("molarflow", r.B, 6)),
            ("__section__", "Energy"),
            (f"Condenser duty (removed) [{u('duty')}]", um.fmt("duty", r.Qc, 6)),
            (f"Reboiler duty (added) [{u('duty')}]", um.fmt("duty", r.Qr, 6)),
            (f"Top temperature [{u('temperature')}]", um.fmt("temperature", r.T[0], 6)),
            (f"Bottom temperature [{u('temperature')}]", um.fmt("temperature", r.T[-1], 6)),
            ("__section__", "Specifications"),
        ]
        for spec, achieved in r.spec_report:
            qty = SPEC_KINDS[spec.kind][2]
            lbl = spec.describe(self.names)
            unit = u(qty)
            rows.append((f"{lbl}" + (f" [{unit}]" if unit else ""),
                         f"target {um.fmt(qty, spec.value, 6)}  →  achieved "
                         f"{um.fmt(qty, achieved, 6)}"))
        cond, reb = getattr(self, "cond", None), getattr(self, "reb", None)
        if cond is not None or reb is not None:
            def val(qty, v):
                return "—" if v is None else um.fmt(qty, v, 5)
            rows.append(("__section__", "Heat exchangers"))
            if cond is not None:
                rows += [
                    (f"Condenser LMTD [{u('dtemp')}]", val("dtemp", cond.lmtd)),
                    (f"Condenser area [{u('area')}]", val("area", cond.area)),
                    (f"Cooling water flow [{u('massflow')}]", val("massflow", cond.cw_mass)),
                ]
            if reb is not None:
                rows += [
                    (f"Reboiler ΔT [{u('dtemp')}]", val("dtemp", reb.dT)),
                    (f"Reboiler area [{u('area')}]", val("area", reb.area)),
                    (f"Steam flow [{u('massflow')}]", val("massflow", reb.steam_mass)),
                ]
        sz = getattr(self, "sizing", None)
        if sz is not None:
            L = u("length")
            rows += [
                ("__section__", "Column sizing"),
                ("Overall tray efficiency", fmt_num(sz.efficiency, 4)),
                ("Actual trays", str(sz.n_trays_actual)),
                (f"Column diameter [{L}]", um.fmt("length", sz.diameter_selected, 4)),
                (f"Column height [{L}]", um.fmt("length", sz.height, 4)),
            ]
        rows.append(("__section__", "Messages"))
        for m in r.messages or ["None"]:
            rows.append((m, ""))
        self._fill(self.summary, ["Quantity", "Value"], rows)

    def _render_streams(self):
        r, um = self.result, self.um
        u = um.label
        streams = [r.feed, r.distillate, r.bottoms]
        rows = [
            (f"Temperature [{u('temperature')}]", *[um.fmt("temperature", s.T) for s in streams]),
            (f"Pressure [{u('pressure')}]", *[um.fmt("pressure", s.P) for s in streams]),
            ("Vapour fraction", *[fmt_num(s.vf, 5) for s in streams]),
            (f"Molar flow [{u('molarflow')}]", *[um.fmt("molarflow", s.flow) for s in streams]),
            (f"Mass flow [{u('massflow')}]",
             *[um.fmt("massflow", s.mass_flow(self.mw)) for s in streams]),
            (f"Molar enthalpy [{u('enthalpy')}]", *[um.fmt("enthalpy", s.h) for s in streams]),
            ("__section__", "Mole fractions"),
        ]
        for i, n in enumerate(self.names):
            rows.append((f"  {n}", *[fmt_num(s.z[i], 6) for s in streams]))
        rows.append(("__section__", f"Component molar flows [{u('molarflow')}]"))
        for i, n in enumerate(self.names):
            rows.append((f"  {n}", *[um.fmt("molarflow", s.flow * s.z[i]) for s in streams]))
        rows.append(("__section__", "Component recovery"))
        for i, n in enumerate(self.names):
            fi = r.feed.flow * r.feed.z[i]
            rows.append((f"  {n}", "1", fmt_num(r.distillate.flow * r.distillate.z[i] / fi, 6),
                         fmt_num(r.bottoms.flow * r.bottoms.z[i] / fi, 6)))
        self._fill(self.streams, ["", "Feed  F", "Distillate  D", "Bottoms  B"], rows)

    def _render_stages(self):
        r, um = self.result, self.um
        u = um.label
        hdr = ["Stage", f"T [{u('temperature')}]", f"P [{u('pressure')}]",
               f"L [{u('molarflow')}]", f"V [{u('molarflow')}]"]
        hdr += [f"x {n}" for n in self.names] + [f"y {n}" for n in self.names]
        rows = []
        N = r.config.n_stages
        for j in range(N):
            tag = str(j + 1)
            if j == 0:
                tag += " (cond.)"
            elif j == N - 1:
                tag += " (reb.)"
            if j + 1 == r.config.feed_stage:
                tag += " ← F"
            y = r.y[j] if not (j == 0 and r.config.condenser == "total") else None
            rows.append((tag, um.fmt("temperature", r.T[j]), um.fmt("pressure", r.P[j]),
                         um.fmt("molarflow", r.L[j]), um.fmt("molarflow", r.V[j]),
                         *[fmt_num(v, 5) for v in r.x[j]],
                         *([fmt_num(v, 5) for v in y] if y is not None else ["—"] * len(self.names))))
        self._fill(self.stages, hdr, rows, stretch_first=False)

    # ---------------------------------------------------------------- export
    def export_csv(self, path):
        r, um = self.result, self.um
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            for title, table in (("SUMMARY", self.summary), ("STREAMS", self.streams),
                                 ("STAGES", self.stages)):
                w.writerow([title])
                w.writerow([table.horizontalHeaderItem(c).text()
                            for c in range(table.columnCount())])
                for i in range(table.rowCount()):
                    w.writerow([table.item(i, c).text() if table.item(i, c) else ""
                                for c in range(table.columnCount())])
                w.writerow([])
