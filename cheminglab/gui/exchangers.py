"""Exchangers page: condenser (cooling water) and reboiler (steam) sizing."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFormLayout, QGroupBox, QHBoxLayout, QLabel, QVBoxLayout

from ..unitops.exchangers import ExchangerError, size_condenser, size_reboiler
from .panels import Panel
from .widgets import QuantityEdit, calc_label, hint


class ExchangersPanel(Panel):
    """Utility inputs (black) and sizing results (blue).

    Sizing needs a solved column; it updates immediately when a utility input
    changes, without re-running the column.
    """
    sized = Signal()        # emitted after every (re)calculation

    COND_IN = [("cw_in", "Cooling water inlet temperature:", "temperature"),
               ("cw_out", "Cooling water outlet temperature:", "temperature"),
               ("U", "Overall coefficient U:", "htc")]
    COND_OUT = [("Q", "Duty Q (heat removed):", "duty"),
                ("T_in", "Process vapour inlet:", "temperature"),
                ("T_out", "Process condensate outlet:", "temperature"),
                ("dT_hot", "ΔT hot end (process in − water out):", "dtemp"),
                ("dT_cold", "ΔT cold end (process out − water in):", "dtemp"),
                ("lmtd", "ΔT log-mean (LMTD):", "dtemp"),
                ("area", "Area A = Q / (U · LMTD):", "area"),
                ("cw_mass", "Cooling water mass flow:", "massflow"),
                ("cw_vol", "Cooling water volume flow:", "volflow")]
    REB_IN = [("steam_P", "Steam pressure (absolute):", "pressure"),
              ("U", "Overall coefficient U:", "htc")]
    REB_OUT = [("Q", "Duty Q (heat added):", "duty"),
               ("T_steam", "Steam saturation temperature:", "temperature"),
               ("latent", "Steam latent heat:", "latent"),
               ("T_proc", "Bottoms (boiling) temperature:", "temperature"),
               ("dT", "ΔT = T steam − T bottoms:", "dtemp"),
               ("area", "Area A = Q / (U · ΔT):", "area"),
               ("steam_mass", "Steam mass flow:", "massflow")]

    def __init__(self, um, parent=None):
        super().__init__(um, parent)
        self.result = None
        self.cond = None        # CondenserSizing
        self.reb = None         # ReboilerSizing
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        self.c_in, self.c_out, self.c_warn = self._group(
            row, "Condenser  (cooling water)", self.COND_IN, self.COND_OUT)
        self.r_in, self.r_out, self.r_warn = self._group(
            row, "Reboiler  (saturated steam)", self.REB_IN, self.REB_OUT)
        lay.addLayout(row)
        self.status = hint("")
        lay.addWidget(self.status)
        lay.addWidget(hint(
            "Q comes from the column solution. Typical U: condensers 500–1000, "
            "steam-heated reboilers 800–1500 W/m²·K. Reboiler ΔT is normally kept "
            "between 10 and 50 K. Water: cp = 4.18 kJ/kg·K."))
        lay.addStretch(1)

    def _group(self, parent_layout, title, inputs, outputs):
        g = QGroupBox(title)
        v = QVBoxLayout(g)
        f = QFormLayout()
        ins, outs = {}, {}
        f.addRow(QLabel("<b>Inputs</b>"))
        for key, lbl, qty in inputs:
            e = QuantityEdit(self.um, qty, required=True)
            e.valueChanged.connect(self._on_edit)
            f.addRow(lbl, e)
            ins[key] = e
        f.addRow(QLabel("<b>Calculated</b>"))
        for key, lbl, qty in outputs:
            e = QuantityEdit(self.um, qty, digits=5)
            e.set_calculated(None)
            f.addRow(lbl, e)
            outs[key] = e
        v.addLayout(f)
        warn = QLabel()
        warn.setObjectName("warn")
        warn.setWordWrap(True)
        v.addWidget(warn)
        parent_layout.addWidget(g)
        return ins, outs, warn

    # ---------------------------------------------------------------- API
    def load(self, case):
        self.case = case
        self._loading = True
        for k, e in self.c_in.items():
            e.set_value(getattr(case.cond_util, k))
        for k, e in self.r_in.items():
            e.set_value(getattr(case.reb_util, k))
        self._loading = False
        self.recalc()

    def set_result(self, result):
        self.result = result
        self.recalc()

    def clear(self):
        self.result = None
        self.recalc()

    def missing(self) -> list:
        return [e for e in list(self.c_in.values()) + list(self.r_in.values())
                if e.is_missing()]

    # ------------------------------------------------------------ internal
    def _on_edit(self, *_):
        if self._loading:
            return
        for k, e in self.c_in.items():
            setattr(self.case.cond_util, k, e.value())
        for k, e in self.r_in.items():
            setattr(self.case.reb_util, k, e.value())
        self.recalc()
        self._changed()

    def recalc(self):
        self.cond = self.reb = None
        r = self.result
        if r is None:
            for e in list(self.c_out.values()) + list(self.r_out.values()):
                e.set_calculated(None)
            self.c_warn.setText("")
            self.r_warn.setText("")
            self.status.setText("Run the column to size the exchangers.")
            self.sized.emit()
            return
        self.status.setText("")
        try:
            self.cond = size_condenser(r.Qc, float(r.T[1]), float(r.T[0]), self.case.cond_util)
            self.c_warn.setText("\n".join("⚠ " + w for w in self.cond.warnings))
        except ExchangerError as exc:
            self.c_warn.setText(f"⚠ {exc}")
        try:
            self.reb = size_reboiler(r.Qr, float(r.T[-1]), self.case.reb_util)
            self.r_warn.setText("\n".join("⚠ " + w for w in self.reb.warnings))
        except ExchangerError as exc:
            self.r_warn.setText(f"⚠ {exc}")
        for outs, obj in ((self.c_out, self.cond), (self.r_out, self.reb)):
            for k, e in outs.items():
                e.set_calculated(getattr(obj, k) if obj is not None else None)
        self.sized.emit()
