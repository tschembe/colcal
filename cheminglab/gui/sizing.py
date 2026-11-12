"""Sizing tab: tray efficiency, actual trays, column diameter and height."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFormLayout, QGroupBox,
                               QHBoxLayout, QHeaderView, QLabel, QTableWidget, QVBoxLayout)

from ..unitops.sizing import SizingError, size_column
from .panels import Panel, _ro_item
from .widgets import CALC_COLOR, QuantityEdit, compact, fmt_num, hint


class SizingPanel(Panel):
    """Tray-column inputs (black) and sizing results (blue).

    Needs a solved column; it updates immediately when an input changes, without
    re-running the column.
    """
    sized = Signal()

    INPUTS = [("tray_spacing", "Tray spacing:", "length"),
              ("flood_fraction", "Fraction of flooding:", "none"),
              ("top_space", "Space above top tray:", "length"),
              ("bottom_space", "Space below bottom tray (sump):", "length")]
    OUTPUTS = [("alpha", "Key relative volatility α (avg. T):", "none"),
               ("mu_feed", "Feed liquid viscosity (avg. T):", "viscosity"),
               ("n_trays_theoretical", "Theoretical trays:", "none"),
               ("n_trays_actual", "Actual trays:", "none"),
               ("d_rect", "Diameter required, rectifying:", "length"),
               ("d_strip", "Diameter required, stripping:", "length"),
               ("diameter_selected", "Column diameter (next 0.1 m):", "length"),
               ("height", "Column height (tangent to tangent):", "length")]
    TRAY_COLS = [("stage", "Stage", None), ("vapour", "Vapour", "massflow_s"),
                 ("liquid", "Liquid", "massflow_s"), ("rho_v", "ρ vap.", "density"),
                 ("rho_l", "ρ liq.", "density"), ("sigma", "σ", "surftension"),
                 ("f_lv", "F_LV", None), ("u_flood", "U flood", "velocity"),
                 ("diameter", "Diameter", "length")]

    def __init__(self, um, parent=None):
        super().__init__(um, parent)
        self.result = self.thermo = self.sizing = None
        lay = QVBoxLayout(self)
        row = QHBoxLayout()

        g1 = QGroupBox("Tray column (sieve / valve trays)")
        f1 = QFormLayout(g1)
        self.ins = {}
        for key, lbl, qty in self.INPUTS:
            e = QuantityEdit(um, qty, required=True)
            e.valueChanged.connect(self._on_edit)
            f1.addRow(lbl, e)
            self.ins[key] = e
        self.eff_mode = compact(QComboBox())
        self.eff_mode.addItem("O'Connell (calculated)", "oconnell")
        self.eff_mode.addItem("User value", "user")
        self.eff_mode.currentIndexChanged.connect(self._on_eff_mode)
        self.eff = QuantityEdit(um, "none", digits=4)
        self.eff.valueChanged.connect(self._on_edit)
        f1.addRow("Overall tray efficiency:", self.eff_mode)
        f1.addRow("", self.eff)
        row.addWidget(g1)

        g2 = QGroupBox("Column size")
        f2 = QFormLayout(g2)
        self.outs = {}
        for key, lbl, qty in self.OUTPUTS:
            e = QuantityEdit(um, qty, digits=4)
            e.set_calculated(None)
            f2.addRow(lbl, e)
            self.outs[key] = e
        row.addWidget(g2)
        lay.addLayout(row)

        self.warn = QLabel()
        self.warn.setObjectName("warn")
        self.warn.setWordWrap(True)
        lay.addWidget(self.warn)

        g3 = QGroupBox("Tray loading (flooding check on every tray)")
        v3 = QVBoxLayout(g3)
        self.table = QTableWidget(0, len(self.TRAY_COLS))
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(21)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        v3.addWidget(self.table)
        lay.addWidget(g3, 1)
        self.status = hint("")
        lay.addWidget(self.status)
        lay.addWidget(hint(
            "Diameter from Fair's flooding correlation (Lygeros–Magoulas fit) on every tray "
            "at the chosen fraction of flooding; efficiency from O'Connell; height = "
            "(actual trays − 1) × spacing + top and bottom space. Liquid properties: "
            "Perry's Handbook (density, viscosity), Mulero & Cachadiña (surface tension)."))
        um.changed.connect(lambda _: self._show())

    # ---------------------------------------------------------------- API
    def load(self, case):
        self.case = case
        s = case.sizing
        self._loading = True
        for k, e in self.ins.items():
            e.set_value(getattr(s, k))
        self.eff_mode.setCurrentIndex(0 if s.efficiency is None else 1)
        self._loading = False
        self._apply_eff_mode()
        self.recalc()

    def set_result(self, result, thermo):
        self.result, self.thermo = result, thermo
        self.recalc()

    def clear(self):
        self.result = None
        self.recalc()

    def missing(self) -> list:
        m = [e for e in self.ins.values() if e.is_missing()]
        if self.eff_mode.currentData() == "user" and self.eff.is_missing():
            m.append(self.eff)
        return m

    # ------------------------------------------------------------ internal
    def _on_eff_mode(self, *_):
        if self._loading:
            return
        if self.eff_mode.currentData() == "user":
            # start from the calculated value, so the user only adjusts it
            self.case.sizing.efficiency = (self.sizing.efficiency_oconnell
                                           if self.sizing is not None else None)
        else:
            self.case.sizing.efficiency = None
        self._apply_eff_mode()
        self.recalc()
        self._changed()

    def _apply_eff_mode(self):
        if self.eff_mode.currentData() == "user":
            self.eff.required = True
            self.eff.set_value(self.case.sizing.efficiency)
        else:
            self.eff.required = False
            self.eff.set_calculated(self.sizing.efficiency_oconnell
                                    if self.sizing is not None else None)

    def _on_edit(self, *_):
        if self._loading:
            return
        for k, e in self.ins.items():
            setattr(self.case.sizing, k, e.value())
        if self.eff_mode.currentData() == "user":
            self.case.sizing.efficiency = self.eff.value()
        self.recalc()
        self._changed()

    def recalc(self):
        self.sizing = None
        self.warn.setText("")
        if self.result is None or self.case is None:
            self.status.setText("Run the column (or apply a design) to size it.")
        elif self.missing():
            self.status.setText("Enter the yellow inputs to size the column.")
        else:
            try:
                self.sizing = size_column(self.result, self.thermo, self.case.sizing)
                self.status.setText("")
                self.warn.setText("\n".join("⚠ " + w for w in self.sizing.warnings))
            except SizingError as exc:
                self.status.setText("")
                self.warn.setText(f"⚠ {exc}")
        self._show()
        self.sized.emit()

    def _show(self):
        s = self.sizing
        for k, e in self.outs.items():
            e.set_calculated(getattr(s, k) if s is not None else None)
        if self.eff_mode.currentData() != "user":
            self.eff.set_calculated(s.efficiency_oconnell if s is not None else None)
        um = self.um
        hdr = [lbl + (f"\n[{um.label(q)}]" if q and um.label(q) else "")
               for _, lbl, q in self.TRAY_COLS]
        self.table.setHorizontalHeaderLabels(hdr)
        trays = s.trays if s is not None else []
        self.table.setRowCount(len(trays))
        for i, t in enumerate(trays):
            for j, (attr, _, q) in enumerate(self.TRAY_COLS):
                v = getattr(t, attr)
                txt = str(v) if attr == "stage" else (
                    um.fmt(q, v, 4) if q else fmt_num(v, 4))
                self.table.setItem(i, j, _ro_item(txt, color=None if attr == "stage"
                                                  else CALC_COLOR))
            if s is not None and abs(t.diameter - s.diameter) < 1e-12:
                self.table.item(i, len(self.TRAY_COLS) - 1).setToolTip(
                    "Largest required diameter: this tray sets the column diameter")
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignCenter)
