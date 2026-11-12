"""Design tab: product targets in, stages / feed stage / reflux out.

Part of the simulation workflow, like the Shortcut tab: the design is shown here, and
'Apply to column' copies it into the simulation case (stages, feed stage, and the
targets as the two specifications) together with its rigorous solution.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QGridLayout, QGroupBox,
                               QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget,
                               QVBoxLayout)

from ..unitops.column import ColumnError, _mass_balance_D
from ..unitops.design import BOTTOM_KINDS, TOP_KINDS
from ..unitops.sizing import SizingError, size_column
from .panels import Panel, _ro_item
from .widgets import CALC_COLOR, QuantityEdit, calc_label, compact, fmt_num, hint

KIND_LABEL = {"dist_molefrac": "Mole fraction", "dist_recovery": "Recovery",
              "bott_molefrac": "Mole fraction", "bott_recovery": "Recovery"}


class DesignPanel(Panel):
    runRequested = Signal()
    applyRequested = Signal()

    def __init__(self, um, parent=None):
        super().__init__(um, parent)
        self.result = None
        lay = QVBoxLayout(self)

        self.g_tg = QGroupBox("Product targets")
        grid = QGridLayout(self.g_tg)
        self.lbl_top = QLabel()
        self.lbl_bot = QLabel()
        self.top_kind = compact(QComboBox())
        self.bot_kind = compact(QComboBox())
        for cb, kinds in ((self.top_kind, TOP_KINDS), (self.bot_kind, BOTTOM_KINDS)):
            for k in kinds:
                cb.addItem(KIND_LABEL[k], k)
            cb.currentIndexChanged.connect(self._on_edit)
        self.top_val = QuantityEdit(um, "none", required=True)
        self.bot_val = QuantityEdit(um, "none", required=True)
        self.rf = QuantityEdit(um, "none", required=True)
        for e in (self.top_val, self.bot_val, self.rf):
            e.valueChanged.connect(self._on_edit)
        grid.addWidget(self.lbl_top, 0, 0)
        grid.addWidget(self.top_kind, 0, 1)
        grid.addWidget(self.top_val, 0, 2)
        grid.addWidget(self.lbl_bot, 1, 0)
        grid.addWidget(self.bot_kind, 1, 1)
        grid.addWidget(self.bot_val, 1, 2)
        grid.addWidget(QLabel("R / Rmin:"), 2, 0)
        grid.addWidget(self.rf, 2, 2)
        grid.addWidget(QLabel("Mass balance:"), 3, 0)
        self.balance = calc_label()
        grid.addWidget(self.balance, 3, 1, 1, 3)
        grid.setColumnStretch(3, 1)
        h = QHBoxLayout()
        self.btn_run = QPushButton("Design column")
        self.btn_use = QPushButton("Apply to column")
        self.btn_use.setToolTip("Copy the designed stage count and feed stage to the "
                                "Column page and the targets to the Specifications page; "
                                "the rigorous solution becomes the current result.")
        self.btn_run.clicked.connect(self.runRequested)
        self.btn_use.clicked.connect(self.applyRequested)
        h.addWidget(self.btn_run)
        h.addWidget(self.btn_use)
        h.addStretch(1)
        grid.addLayout(h, 4, 0, 1, 4)
        lay.addWidget(self.g_tg)

        g2 = QGroupBox("Designed column")
        v2 = QVBoxLayout(g2)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Quantity", "Shortcut estimate (FUG)",
                                              "Rigorous design (MESH)"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(21)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        v2.addWidget(self.table)
        self.status = hint("")
        v2.addWidget(self.status)
        lay.addWidget(g2, 1)
        lay.addWidget(hint(
            "You give the product targets and R/Rmin; the program determines the number "
            "of stages, the feed stage and the reflux ratio. Design procedure: the targets fix D by mass balance; Rmin is found from the "
            "equilibrium curve (with tangent-pinch check, valid for non-ideal mixtures); "
            "the column is the smallest one whose rigorous MESH solution meets the "
            "targets at R = (R/Rmin)·Rmin, with the feed on the stage giving the best "
            "separation. The final R is the reflux at which that column meets the "
            "targets exactly."))
        um.changed.connect(lambda _: self._show())

    # ---------------------------------------------------------------- API
    def load(self, case):
        self.case = case
        self._loading = True
        d = case.design
        self.top_kind.setCurrentIndex(TOP_KINDS.index(d.top_kind))
        self.bot_kind.setCurrentIndex(BOTTOM_KINDS.index(d.bott_kind))
        self.top_val.set_value(d.top_value)
        self.bot_val.set_value(d.bott_value)
        self.rf.set_value(d.r_factor)
        self._loading = False
        self.load_components()
        self.clear()

    def load_components(self):
        th_tb = self._keys()
        if th_tb is None:
            return
        lk, hk = th_tb
        n = self.case.components
        self.lbl_top.setText(f"Light key ({n[lk]}) in distillate:")
        self.lbl_bot.setText(f"Heavy key ({n[hk]}) in bottoms:")
        self._update_balance()

    def set_result(self, dres):
        self.result = dres
        self.btn_use.setEnabled(True)
        self._show()

    def clear(self):
        self.result = None
        self.btn_use.setEnabled(False)
        self._show()

    def refresh_sizing(self):
        """Sizing inputs changed: re-size the designed column."""
        if self.result is not None:
            self._show()

    def _sizing(self):
        """The designed column sized with the Sizing-tab inputs (None if not possible)."""
        try:
            return size_column(self.result.column, self.case.thermo(), self.case.sizing)
        except (SizingError, TypeError, ValueError):
            return None

    def mark_stale(self):
        if self.result is not None:
            self.status.setText("Inputs changed since this design – design again (F7).")

    # ------------------------------------------------------------ internal
    def _keys(self):
        if self.case is None:
            return None
        try:
            th = self.case.thermo()
        except Exception:  # noqa: BLE001
            return None
        lk = int(th.tb.argmin())
        return lk, 1 - lk

    def _on_edit(self, *_):
        if self._loading:
            return
        d = self.case.design
        d.top_kind = self.top_kind.currentData()
        d.bott_kind = self.bot_kind.currentData()
        d.top_value = self.top_val.value()
        d.bott_value = self.bot_val.value()
        d.r_factor = self.rf.value()
        self._update_balance()
        self._changed()

    def _update_balance(self):
        """D and product compositions implied by the targets (blue)."""
        keys = self._keys()
        d = self.case.design
        if keys is None or d.top_value is None or d.bott_value is None:
            self.balance.setText("—")
            return
        try:
            feed = self.case.feed_stream()
            lk, hk = keys
            D, d_lk = _mass_balance_D(d.specs(lk, hk), feed, 2)
        except (ValueError, ColumnError) as exc:
            self.balance.setText(f"<span style='color:#a00000'>{exc}</span>")
            return
        except Exception:  # noqa: BLE001 - incomplete feed etc.
            self.balance.setText("—")
            return
        F = feed.flow
        xb = (F * feed.z[lk] - d_lk) / (F - D)
        name = self.case.components[lk]
        um = self.um
        self.balance.setText(
            f"D = {um.fmt('molarflow', D, 5)} {um.label('molarflow')},  "
            f"x {name}: distillate {fmt_num(d_lk / D, 5)}, bottoms {fmt_num(xb, 5)}")

    def _show(self):
        self.table.setRowCount(0)
        r = self.result
        if r is None:
            self.status.setText("Not designed yet: enter the targets and press "
                                "Design column (F7).")
            return
        self.status.setText("")
        um, fug, col = self.um, r.shortcut, r.column
        u = um.label
        dash = "—"

        def f(v, digits=5):
            return dash if v is None else fmt_num(v, digits)

        def q(qty, v):
            return dash if v is None else um.fmt(qty, v, 5)
        rows = [
            ("Minimum reflux Rmin",
             f(fug.r_min) + "  (Underwood)" if fug else dash,
             f(r.r_min) + "  (equilibrium curve)"),
            ("Reflux ratio R", f(fug.r) if fug else dash, f(col.R)),
            ("R / Rmin", f(r.targets.r_factor, 4) if fug else dash, f(r.r_ratio, 4)),
            ("Stages (incl. condenser + reboiler)",
             str(fug.n_stages_column) if fug else dash, str(r.n_stages)),
            ("Trays (theoretical)", str(fug.n_stages_column - 2) if fug else dash,
             str(r.n_stages - 2)),
            ("Feed stage", str(fug.feed_stage_column) if fug else dash, str(r.feed_stage)),
            (f"Distillate rate [{u('molarflow')}]", q("molarflow", fug.D if fug else None),
             q("molarflow", col.D)),
            (f"Bottoms rate [{u('molarflow')}]", q("molarflow", fug.B if fug else None),
             q("molarflow", col.B)),
            (f"Top temperature [{u('temperature')}]",
             q("temperature", fug.T_top if fug else None), q("temperature", col.T[0])),
            (f"Bottom temperature [{u('temperature')}]",
             q("temperature", fug.T_bottom if fug else None), q("temperature", col.T[-1])),
            (f"Condenser duty [{u('duty')}]", dash, q("duty", col.Qc)),
            (f"Reboiler duty [{u('duty')}]", dash, q("duty", col.Qr)),
        ]
        sz = self._sizing()
        if sz is not None:
            rows += [
                ("Overall tray efficiency", dash, f(sz.efficiency, 3)),
                ("Actual trays", dash, str(sz.n_trays_actual)),
                (f"Column diameter [{u('length')}]", dash, q("length", sz.diameter_selected)),
                (f"Column height [{u('length')}]", dash, q("length", sz.height)),
            ]
        names = self.case.components
        for spec, achieved in col.spec_report:
            rows.append((f"{spec.describe(names)} (target {fmt_num(spec.value, 6)})", dash,
                         fmt_num(achieved, 6)))
        self.table.setRowCount(len(rows))
        for i, (a, b, c) in enumerate(rows):
            self.table.setItem(i, 0, _ro_item(a, Qt.AlignLeft | Qt.AlignVCenter))
            self.table.setItem(i, 1, _ro_item(b, color=CALC_COLOR))
            self.table.setItem(i, 2, _ro_item(c, color=CALC_COLOR))
        msgs = [m for m in r.messages + col.messages if m]
        if fug and fug.n_stages_column != r.n_stages:
            msgs.insert(0, f"The rigorous design needs {r.n_stages} stages where the "
                           f"shortcut estimated {fug.n_stages_column}.")
        self.status.setText("  ".join(dict.fromkeys(msgs)))
