"""Input pages: Components, Feed, Column, Specifications, Shortcut (FUG)."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QPushButton, QRadioButton, QSpinBox, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget, QAbstractItemView,
)

from ..core import components as complib
from ..unitops.column import SPEC_KINDS, Spec
from ..unitops.shortcut import shortcut, feed_q
from .widgets import QuantityEdit, UnitManager, fmt_num, hint


def _ro_item(text, align=Qt.AlignRight | Qt.AlignVCenter):
    it = QTableWidgetItem(text)
    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
    it.setTextAlignment(align)
    return it


class Panel(QWidget):
    edited = Signal()            # an input changed (results become stale)
    message = Signal(str)        # line for the message log

    def __init__(self, um: UnitManager, parent=None):
        super().__init__(parent)
        self.um = um
        self.case = None
        self._loading = False

    def _changed(self):
        if not self._loading:
            self.edited.emit()


# =================================================================== Components
class ComponentsPanel(Panel):
    componentsChanged = Signal()
    thermoChanged = Signal()     # property method or its parameters changed

    PROPS = [  # label, attribute, quantity
        ("Formula", "formula", None),
        ("Molecular weight", "mw", "kg/kmol"),
        ("Normal boiling point", "tb", "temperature"),
        ("Critical temperature", "tc", "temperature"),
        ("Critical pressure", "pc", "pressure"),
        ("Heat of vaporization (Tb)", "dhvap_b", "enthalpy"),
        ("Liquid heat capacity", "cpl", "heatcap"),
        ("Antoine A", "antoine0", "-"),
        ("Antoine B", "antoine1", "-"),
        ("Antoine C", "antoine2", "-"),
        ("Antoine range", "t_range", "°C"),
    ]

    def __init__(self, um, parent=None):
        super().__init__(um, parent)
        lay = QVBoxLayout(self)

        g = QGroupBox("Component list")
        f = QFormLayout(g)
        self.combos = []
        for i in range(2):
            cb = QComboBox()
            cb.addItems(complib.names())
            cb.currentTextChanged.connect(lambda _t, i=i: self._on_pick(i))
            self.combos.append(cb)
            f.addRow(f"Component {i + 1}:", cb)
        lay.addWidget(g)

        g2 = QGroupBox("Property method")
        f2 = QFormLayout(g2)
        self.model = QComboBox()
        self.model.addItem("Ideal (Raoult's law + Antoine)", "ideal")
        self.model.addItem("NRTL activity model (modified Raoult)", "nrtl")
        self.model.addItem("Peng-Robinson EOS  (planned)", "pr")
        self.model.model().item(2).setEnabled(False)
        self.model.currentIndexChanged.connect(self._on_model)
        f2.addRow("Model:", self.model)
        self.warn = QLabel()
        self.warn.setObjectName("warn")
        self.warn.setWordWrap(True)
        f2.addRow(self.warn)
        lay.addWidget(g2)

        # NRTL binary parameters
        self.g_nrtl = QGroupBox("NRTL binary parameters   τij = aij + bij / T[K],  "
                                "Gij = exp(−α τij)")
        gl = QGridLayout(self.g_nrtl)
        self.p_edit = {}
        layout_spec = [("a12", 0, 0), ("a21", 0, 2), ("b12", 1, 0), ("b21", 1, 2),
                       ("alpha", 2, 0)]
        for key, r, c in layout_spec:
            lbl = {"alpha": "α (non-randomness):", "b12": "b12 [K]:", "b21": "b21 [K]:"}.get(
                key, f"{key}:")
            e = QuantityEdit(um, "none", width=90)
            e.valueChanged.connect(lambda _v, k=key: self._on_param(k))
            gl.addWidget(QLabel(lbl), r, c)
            gl.addWidget(e, r, c + 1)
            self.p_edit[key] = e
        self.p_src = QLabel()
        btn = QPushButton("Reset to databank")
        btn.clicked.connect(self._reset_params)
        gl.addWidget(self.p_src, 2, 2)
        gl.addWidget(btn, 2, 3)
        gl.setColumnStretch(4, 1)
        lay.addWidget(self.g_nrtl)

        g4 = QGroupBox("Phase behaviour (at feed pressure)")
        f4 = QFormLayout(g4)
        self.azeo = QLabel("—")
        self.ginf = QLabel("—")
        self.azeo.setWordWrap(True)
        f4.addRow("Azeotrope:", self.azeo)
        f4.addRow("γ∞ (infinite dilution):", self.ginf)
        lay.addWidget(g4)

        g3 = QGroupBox("Pure-component properties")
        v3 = QVBoxLayout(g3)
        self.table = QTableWidget(len(self.PROPS), 3)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(21)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        v3.addWidget(self.table)
        lay.addWidget(g3, 1)
        lay.addWidget(hint("Binary mixtures. Antoine form: log10(P/mmHg) = A − B/(C + T/°C). "
                           "NRTL with all parameters zero is identical to Raoult's law."))
        um.changed.connect(lambda _: self.refresh_table())

    def load(self, case):
        self.case = case
        self._loading = True
        for cb, name in zip(self.combos, case.components):
            cb.setCurrentText(name)
        self.model.setCurrentIndex(0 if case.thermo_model == "ideal" else 1)
        self._load_params()
        self._loading = False
        self.refresh_table()

    # ---------------------------------------------------------- thermo model
    def _load_params(self):
        was = self._loading
        self._loading = True
        for k, e in self.p_edit.items():
            e.set_value(self.case.nrtl.get(k, 0.0))
        self._loading = was
        self.g_nrtl.setVisible(self.case.thermo_model == "nrtl")
        self._update_source()

    def _update_source(self):
        from ..core import nrtl_data
        db = nrtl_data.lookup(*self.case.components)
        if db is None:
            txt = "Source: none in databank (zeros)"
        elif all(abs(db[k] - self.case.nrtl.get(k, 0.0)) < 1e-12 for k in db):
            txt = "Source: built-in databank"
        else:
            txt = "Source: user-modified"
        self.p_src.setText(txt)

    def _on_model(self, _i):
        if self._loading or self.case is None:
            return
        self.case.thermo_model = self.model.currentData()
        self.g_nrtl.setVisible(self.case.thermo_model == "nrtl")
        self.refresh_table()
        self.thermoChanged.emit()
        self._changed()

    def _on_param(self, key):
        if self._loading:
            return
        v = self.p_edit[key].value()
        if key == "alpha" and not 0.0 < v <= 1.0:
            self.message.emit("NRTL α must be between 0 and 1 (typically 0.2–0.47).")
            self.p_edit[key].set_value(self.case.nrtl.get("alpha", 0.3))
            return
        self.case.nrtl[key] = v
        self._update_source()
        self.refresh_table()
        self.thermoChanged.emit()
        self._changed()

    def _reset_params(self):
        found = self.case.reset_nrtl()
        self._load_params()
        self.refresh_table()
        self.message.emit("NRTL parameters reset to databank." if found else
                          "No databank parameters for this pair; set to zero (ideal).")
        self.thermoChanged.emit()
        self._changed()

    def _phase_info(self):
        try:
            th = self.case.thermo()
            P = self.case.feed.P
            az = th.azeotrope(P)
            names = self.case.components
            if az is None:
                self.azeo.setText("None (the more volatile component stays more volatile "
                                  "over the whole composition range)")
            else:
                T = az[1]
                kind = "minimum-boiling" if T < th.tsat(P).min() else "maximum-boiling"
                self.azeo.setText(
                    f"<b>{kind}</b> at x {names[0]} = {az[0]:.4f}, "
                    f"T = {self.um.fmt('temperature', T)} {self.um.label('temperature')}. "
                    "Distillation products cannot cross this composition.")
            ends = np.array([[1e-9, 1 - 1e-9], [1 - 1e-9, 1e-9]])
            T_ends = th.bubble_T(ends, np.full(2, P))
            g1 = th.gamma(T_ends[0], ends[0])[0]
            g2 = th.gamma(T_ends[1], ends[1])[1]
            self.ginf.setText(f"{names[0]} in {names[1]}: {g1:.3g}     "
                              f"{names[1]} in {names[0]}: {g2:.3g}")
        except Exception as exc:  # noqa: BLE001 - informational only
            self.azeo.setText(f"(not available: {exc})")
            self.ginf.setText("—")

    def _on_pick(self, i):
        if self._loading or self.case is None:
            return
        names = [cb.currentText() for cb in self.combos]
        if names[0] == names[1]:
            self.message.emit("Both components cannot be the same; choice reverted.")
            self._loading = True
            self.combos[i].setCurrentText(self.case.components[i])
            self._loading = False
            return
        self.case.components = names
        found = self.case.reset_nrtl()
        if found and self.case.thermo_model == "ideal":
            self.case.thermo_model = "nrtl"
            self.message.emit(f"NRTL databank parameters found for {names[0]} / {names[1]}: "
                              "property method switched to NRTL.")
        self._loading = True
        self.model.setCurrentIndex(0 if self.case.thermo_model == "ideal" else 1)
        self._loading = False
        self._load_params()
        self.refresh_table()
        self.componentsChanged.emit()
        self._changed()

    def refresh_table(self):
        if self.case is None:
            return
        comps = [complib.get(n) for n in self.case.components]
        self.table.setHorizontalHeaderLabels(["Property", comps[0].name, comps[1].name])
        um = self.um
        for r, (lbl, attr, qty) in enumerate(self.PROPS):
            unit = ""
            if qty in ("temperature", "pressure", "enthalpy", "heatcap"):
                unit = um.label(qty)
            elif qty not in (None, "-"):
                unit = qty
            self.table.setItem(r, 0, _ro_item(f"{lbl}" + (f"  [{unit}]" if unit else ""),
                                              Qt.AlignLeft | Qt.AlignVCenter))
            for c, comp in enumerate(comps):
                if attr.startswith("antoine"):
                    v = fmt_num(comp.antoine[int(attr[-1])], 7)
                elif attr == "t_range":
                    v = f"{comp.t_range[0]} … {comp.t_range[1]}"
                elif attr == "formula":
                    v = comp.formula
                else:
                    raw = getattr(comp, attr)
                    v = fmt_num(um.show(qty, raw), 5) if qty in (
                        "temperature", "pressure", "enthalpy", "heatcap") else fmt_num(raw, 5)
                self.table.setItem(r, c + 1, _ro_item(v))
        polar = [c.name for c in comps if c.polar]
        nrtl = self.case.thermo_model == "nrtl"
        all_zero = all(abs(self.case.nrtl.get(k, 0.0)) < 1e-15
                       for k in ("a12", "a21", "b12", "b21"))
        if polar and not nrtl:
            self.warn.setText("⚠ " + ", ".join(polar) + " forms strongly non-ideal "
                              "mixtures. The ideal model can be badly wrong here "
                              "(e.g. azeotropes are not predicted). Select NRTL.")
        elif polar and nrtl and all_zero:
            self.warn.setText("⚠ No NRTL parameters for this pair in the databank: with "
                              "all parameters zero NRTL equals Raoult's law. Enter "
                              "parameters from the literature (e.g. DECHEMA).")
        else:
            self.warn.setText("")
        self._phase_info()


# ========================================================================= Feed
class FeedPanel(Panel):
    def __init__(self, um, parent=None):
        super().__init__(um, parent)
        lay = QVBoxLayout(self)

        g = QGroupBox("Feed stream  F")
        f = QFormLayout(g)
        self.flow = QuantityEdit(um, "molarflow")
        f.addRow("Molar flow:", self.flow)
        row = QHBoxLayout()
        self.rb_vf = QRadioButton("Pressure && vapour fraction")
        self.rb_tp = QRadioButton("Temperature && pressure")
        self.grp = QButtonGroup(self)
        self.grp.addButton(self.rb_vf)
        self.grp.addButton(self.rb_tp)
        row.addWidget(self.rb_vf)
        row.addWidget(self.rb_tp)
        row.addStretch(1)
        f.addRow("Specify:", row)
        self.P = QuantityEdit(um, "pressure")
        self.T = QuantityEdit(um, "temperature")
        self.vf = QuantityEdit(um, "none")
        f.addRow("Pressure:", self.P)
        f.addRow("Temperature:", self.T)
        f.addRow("Vapour fraction:", self.vf)
        lay.addWidget(g)

        g2 = QGroupBox("Composition (mole fractions)")
        v2 = QVBoxLayout(g2)
        self.table = QTableWidget(2, 1)
        self.table.setHorizontalHeaderLabels(["Mole fraction"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(22)
        self.table.setFixedHeight(72)
        self.table.itemChanged.connect(self._on_comp)
        v2.addWidget(self.table)
        h = QHBoxLayout()
        self.sum_lbl = QLabel()
        btn = QPushButton("Normalize")
        btn.clicked.connect(self._normalize)
        h.addWidget(self.sum_lbl)
        h.addStretch(1)
        h.addWidget(btn)
        v2.addLayout(h)
        lay.addWidget(g2)

        g3 = QGroupBox("Calculated feed condition")
        f3 = QFormLayout(g3)
        self.calc = {}
        for key, lbl in (("phase", "Phase:"), ("T", "Temperature:"), ("vf", "Vapour fraction:"),
                         ("tb", "Bubble point:"), ("td", "Dew point:"),
                         ("q", "Thermal condition q:"), ("h", "Molar enthalpy:")):
            self.calc[key] = QLabel("—")
            f3.addRow(lbl, self.calc[key])
        lay.addWidget(g3)
        lay.addWidget(hint("q = 1 saturated liquid, q = 0 saturated vapour, q > 1 "
                           "subcooled, q < 0 superheated."))
        lay.addStretch(1)

        for w in (self.flow, self.P, self.T, self.vf):
            w.valueChanged.connect(self._on_edit)
        self.rb_vf.toggled.connect(self._on_edit)
        um.changed.connect(lambda _: self.recalc())

    def load(self, case):
        self.case = case
        fd = case.feed
        self._loading = True
        self.flow.set_value(fd.flow)
        self.P.set_value(fd.P)
        self.T.set_value(fd.T)
        self.vf.set_value(fd.vf)
        (self.rb_tp if fd.mode == "TP" else self.rb_vf).setChecked(True)
        self.load_components()
        self._loading = False
        self._sync_enabled()
        self.recalc()

    def load_components(self):
        was = self._loading
        self._loading = True
        names = self.case.components
        self.table.setRowCount(len(names))
        self.table.setVerticalHeaderLabels(names)
        for i, zi in enumerate(self.case.feed.z):
            it = QTableWidgetItem(fmt_num(zi, 6))
            it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(i, 0, it)
        self._loading = was
        self._update_sum()
        if not was:
            self.recalc()

    def _sync_enabled(self):
        tp = self.rb_tp.isChecked()
        self.T.setEnabled(tp)
        self.vf.setEnabled(not tp)

    def _on_edit(self, *_):
        if self._loading:
            return
        fd = self.case.feed
        fd.flow = self.flow.value()
        fd.P = self.P.value()
        fd.T = self.T.value()
        fd.vf = min(max(self.vf.value(), 0.0), 1.0)
        fd.mode = "TP" if self.rb_tp.isChecked() else "PVF"
        self._sync_enabled()
        self.recalc()
        self._changed()

    def _on_comp(self, item):
        if self._loading:
            return
        try:
            v = float(item.text().replace(",", "."))
            if v < 0:
                raise ValueError
        except ValueError:
            self.message.emit("Mole fraction must be a non-negative number.")
            self._loading = True
            item.setText(fmt_num(self.case.feed.z[item.row()], 6))
            self._loading = False
            return
        z = list(self.case.feed.z)
        z[item.row()] = v
        # binary convenience: complete the other fraction automatically
        if len(z) == 2 and v <= 1.0:
            z[1 - item.row()] = 1.0 - v
            self._loading = True
            self.table.item(1 - item.row(), 0).setText(fmt_num(1.0 - v, 6))
            self._loading = False
        self.case.feed.z = z
        self._update_sum()
        self.recalc()
        self._changed()

    def _normalize(self):
        z = np.asarray(self.case.feed.z, dtype=float)
        if z.sum() <= 0:
            return
        self.case.feed.z = list(z / z.sum())
        self.load_components()
        self._changed()

    def _update_sum(self):
        s = float(np.sum(self.case.feed.z))
        ok = abs(s - 1.0) < 1e-6
        self.sum_lbl.setText(f"Sum = {s:.6f}  " + ("✓" if ok else "✗ (must be 1)"))

    def recalc(self):
        if self.case is None:
            return
        um = self.um
        try:
            th = self.case.thermo()
            st = self.case.feed_stream(th)
            tb = th.bubble_T(st.z, st.P)[0]
            td = th.dew_T(st.z, st.P)[0]
            q = feed_q(th, st)
        except Exception as exc:  # noqa: BLE001 - show any input problem
            for lbl in self.calc.values():
                lbl.setText("—")
            self.calc["phase"].setText(f"<span style='color:#a00000'>{exc}</span>")
            return
        if st.vf <= 0.0:
            phase = "Liquid" + (" (saturated)" if abs(st.T - tb) < 0.01 else " (subcooled)")
        elif st.vf >= 1.0:
            phase = "Vapour" + (" (saturated)" if abs(st.T - td) < 0.01 else " (superheated)")
        else:
            phase = "Two-phase (liquid + vapour)"
        self.calc["phase"].setText(phase)
        self.calc["T"].setText(f"{um.fmt('temperature', st.T)} {um.label('temperature')}")
        self.calc["vf"].setText(fmt_num(st.vf, 5))
        self.calc["tb"].setText(f"{um.fmt('temperature', tb)} {um.label('temperature')}")
        self.calc["td"].setText(f"{um.fmt('temperature', td)} {um.label('temperature')}")
        self.calc["q"].setText(fmt_num(q, 5))
        self.calc["h"].setText(f"{um.fmt('enthalpy', st.h)} {um.label('enthalpy')}")


# ======================================================================= Column
class ColumnPanel(Panel):
    def __init__(self, um, parent=None):
        super().__init__(um, parent)
        lay = QVBoxLayout(self)
        g = QGroupBox("Configuration")
        f = QFormLayout(g)
        self.n = QSpinBox()
        self.n.setRange(3, 300)
        self.fs = QSpinBox()
        self.fs.setRange(2, 300)
        self.cond = QComboBox()
        self.cond.addItems(["Total condenser", "Partial condenser (vapour distillate)"])
        f.addRow("Number of stages:", self.n)
        f.addRow("Feed stage:", self.fs)
        f.addRow("Condenser:", self.cond)
        f.addRow("Reboiler:", QLabel("Kettle (partial, equilibrium stage)"))
        lay.addWidget(g)

        g2 = QGroupBox("Pressure")
        f2 = QFormLayout(g2)
        self.ptop = QuantityEdit(um, "pressure")
        self.dp = QuantityEdit(um, "dpressure")
        self.pbot = QLabel()
        f2.addRow("Condenser (top) pressure:", self.ptop)
        f2.addRow("Pressure drop per stage:", self.dp)
        f2.addRow("Reboiler (bottom) pressure:", self.pbot)
        lay.addWidget(g2)

        self.info = hint("")
        lay.addWidget(self.info)
        lay.addStretch(1)

        self.n.valueChanged.connect(self._on_edit)
        self.fs.valueChanged.connect(self._on_edit)
        self.cond.currentIndexChanged.connect(self._on_edit)
        self.ptop.valueChanged.connect(self._on_edit)
        self.dp.valueChanged.connect(self._on_edit)
        um.changed.connect(lambda _: self._update_info())

    def load(self, case):
        self.case = case
        c = case.column
        self._loading = True
        self.n.setValue(c.n_stages)
        self.fs.setMaximum(c.n_stages)
        self.fs.setValue(c.feed_stage)
        self.cond.setCurrentIndex(0 if c.condenser == "total" else 1)
        self.ptop.set_value(c.p_top)
        self.dp.set_value(c.dp_stage)
        self._loading = False
        self._update_info()

    def _on_edit(self, *_):
        if self._loading:
            return
        c = self.case.column
        c.n_stages = self.n.value()
        self.fs.setMaximum(c.n_stages)
        c.feed_stage = self.fs.value()
        c.condenser = "total" if self.cond.currentIndex() == 0 else "partial"
        c.p_top = self.ptop.value()
        c.dp_stage = max(self.dp.value(), 0.0)
        self._update_info()
        self._changed()

    def _update_info(self):
        c = self.case.column
        pb = c.p_top + c.dp_stage * (c.n_stages - 1)
        self.pbot.setText(f"{self.um.fmt('pressure', pb)} {self.um.label('pressure')}")
        self.info.setText(
            f"Stage 1 is the condenser, stage {c.n_stages} is the reboiler, so the column "
            f"has {c.n_stages - 2} trays (theoretical stages). The feed enters on stage "
            f"{c.feed_stage}, with {c.feed_stage - 2} tray(s) above it.")


# ======================================================================== Specs
class SpecsPanel(Panel):
    DEFAULTS = {"reflux_ratio": 2.0, "distillate_rate": None, "bottoms_rate": None,
                "boilup_ratio": 2.5, "dist_molefrac": 0.95, "bott_molefrac": 0.05,
                "dist_recovery": 0.95, "bott_recovery": 0.95,
                "condenser_duty": 1000.0, "reboiler_duty": 1000.0}

    def __init__(self, um, parent=None):
        super().__init__(um, parent)
        lay = QVBoxLayout(self)
        g = QGroupBox("Column specifications (2 degrees of freedom)")
        grid = QGridLayout(g)
        grid.addWidget(QLabel("<b>Specification</b>"), 0, 1)
        grid.addWidget(QLabel("<b>Component</b>"), 0, 2)
        grid.addWidget(QLabel("<b>Value</b>"), 0, 3)
        self.kind_cb, self.comp_cb, self.val = [], [], []
        keys = list(SPEC_KINDS)
        for r in range(2):
            grid.addWidget(QLabel(f"Spec {r + 1}:"), r + 1, 0)
            kc = QComboBox()
            for k in keys:
                kc.addItem(SPEC_KINDS[k][0], k)
            cc = QComboBox()
            ve = QuantityEdit(um, "none", width=100)
            kc.currentIndexChanged.connect(lambda _i, r=r: self._on_kind(r))
            cc.currentIndexChanged.connect(lambda _i, r=r: self._on_edit(r))
            ve.valueChanged.connect(lambda _v, r=r: self._on_edit(r))
            grid.addWidget(kc, r + 1, 1)
            grid.addWidget(cc, r + 1, 2)
            grid.addWidget(ve, r + 1, 3)
            self.kind_cb.append(kc)
            self.comp_cb.append(cc)
            self.val.append(ve)
        grid.setColumnStretch(3, 1)
        lay.addWidget(g)
        lay.addWidget(hint(
            "With feed, pressure and stage count fixed, a column with a condenser and "
            "a reboiler has two degrees of freedom. Common pairs:\n"
            "  • Reflux ratio + Distillate rate (direct, fastest)\n"
            "  • Distillate mole fraction + Bottoms mole fraction (design targets)\n"
            "  • Reflux ratio + Recovery of a component\n"
            "Mole-fraction and recovery specs are met by iterating on R and D; "
            "unreachable targets (too few stages) give a warning."))
        lay.addStretch(1)

    def load(self, case):
        self.case = case
        self._loading = True
        self.load_components()
        for r, s in enumerate(case.specs):
            self.kind_cb[r].setCurrentIndex(list(SPEC_KINDS).index(s.kind))
            self.comp_cb[r].setCurrentIndex(s.component)
            self.val[r].set_quantity(SPEC_KINDS[s.kind][2])
            self.val[r].set_value(s.value)
            self.comp_cb[r].setEnabled(SPEC_KINDS[s.kind][1])
        self._loading = False

    def load_components(self):
        was = self._loading
        self._loading = True
        for r, cc in enumerate(self.comp_cb):
            idx = cc.currentIndex()
            cc.clear()
            cc.addItems(self.case.components)
            cc.setCurrentIndex(max(self.case.specs[r].component if self.case else idx, 0))
        self._loading = was

    def _on_kind(self, r):
        if self._loading:
            return
        kind = self.kind_cb[r].currentData()
        needs_comp = SPEC_KINDS[kind][1]
        self.comp_cb[r].setEnabled(needs_comp)
        self.val[r].set_quantity(SPEC_KINDS[kind][2])
        d = self.DEFAULTS[kind]
        if d is None:
            d = 0.5 * self.case.feed.flow
        self.val[r].set_value(d)
        self._on_edit(r)

    def _on_edit(self, r):
        if self._loading:
            return
        self.case.specs[r] = Spec(self.kind_cb[r].currentData(), self.val[r].value(),
                                  max(self.comp_cb[r].currentIndex(), 0))
        self._changed()

    def set_specs(self, specs):
        self.case.specs = specs
        self.load(self.case)


# ===================================================================== Shortcut
class ShortcutPanel(Panel):
    applied = Signal()

    def __init__(self, um, parent=None):
        super().__init__(um, parent)
        lay = QVBoxLayout(self)
        g = QGroupBox("Fenske – Underwood – Gilliland shortcut design")
        f = QFormLayout(g)
        self.keys = QLabel()
        f.addRow("Keys:", self.keys)
        self.rec_lk = QuantityEdit(um, "none")
        self.rec_hk = QuantityEdit(um, "none")
        self.rf = QuantityEdit(um, "none")
        f.addRow("Light-key recovery in distillate:", self.rec_lk)
        f.addRow("Heavy-key recovery in bottoms:", self.rec_hk)
        f.addRow("R / Rmin:", self.rf)
        h = QHBoxLayout()
        self.btn_calc = QPushButton("Calculate")
        self.btn_apply = QPushButton("Apply to column")
        self.btn_apply.setEnabled(False)
        h.addWidget(self.btn_calc)
        h.addWidget(self.btn_apply)
        h.addStretch(1)
        f.addRow(h)
        lay.addWidget(g)

        g2 = QGroupBox("Shortcut results")
        self.res_tbl = QTableWidget(0, 2)
        self.res_tbl.setHorizontalHeaderLabels(["Quantity", "Value"])
        self.res_tbl.verticalHeader().setVisible(False)
        self.res_tbl.verticalHeader().setDefaultSectionSize(21)
        self.res_tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.res_tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        v2 = QVBoxLayout(g2)
        v2.addWidget(self.res_tbl)
        lay.addWidget(g2, 1)
        lay.addWidget(hint("Uses the column pressures from the Column page. 'Apply' copies "
                           "the stage count, feed stage, R and D to the rigorous column."))

        self.btn_calc.clicked.connect(self.calculate)
        self.btn_apply.clicked.connect(self.apply)
        for w in (self.rec_lk, self.rec_hk, self.rf):
            w.valueChanged.connect(self._on_edit)
        um.changed.connect(lambda _: self._show())
        self.result = None

    def load(self, case):
        self.case = case
        self._loading = True
        self.rec_lk.set_value(case.shortcut.rec_lk)
        self.rec_hk.set_value(case.shortcut.rec_hk)
        self.rf.set_value(case.shortcut.r_factor)
        self._loading = False
        self.update_keys()
        self.result = None
        self._show()

    def _key_indices(self):
        th = self.case.thermo()
        order = list(np.argsort(th.tb))
        return int(order[0]), int(order[-1])

    def update_keys(self):
        lk, hk = self._key_indices()
        n = self.case.components
        self.keys.setText(f"LK = {n[lk]},  HK = {n[hk]}")
        self.result = None
        self.btn_apply.setEnabled(False)
        self._show()

    def _on_edit(self, *_):
        if self._loading:
            return
        sc = self.case.shortcut
        sc.rec_lk, sc.rec_hk, sc.r_factor = self.rec_lk.value(), self.rec_hk.value(), self.rf.value()
        self._changed()

    def calculate(self):
        try:
            th = self.case.thermo()
            feed = self.case.feed_stream(th)
            c = self.case.column
            lk, hk = self._key_indices()
            sc = self.case.shortcut
            self.result = shortcut(th, feed, c.p_top, c.p_top + c.dp_stage * (c.n_stages - 1),
                                   lk, hk, sc.rec_lk, sc.rec_hk, sc.r_factor, c.condenser)
        except Exception as exc:  # noqa: BLE001
            self.result = None
            self.btn_apply.setEnabled(False)
            self.message.emit(f"Shortcut error: {exc}")
            self._show()
            return
        r = self.result
        self.message.emit(f"Shortcut: Nmin = {r.n_min:.2f}, Rmin = {r.r_min:.3f}, "
                          f"N = {r.n_theoretical:.2f} at R = {r.r:.3f} -> column of "
                          f"{r.n_stages_column} stages, feed on stage {r.feed_stage_column}")
        self.btn_apply.setEnabled(True)
        self._show()

    def _show(self):
        self.res_tbl.setRowCount(0)
        r = self.result
        if r is None or self.case is None:
            return
        um = self.um
        n = self.case.components
        T = um.label("temperature")
        rows = [
            ("Relative volatility α (top)", fmt_num(r.alpha_top, 5)),
            ("Relative volatility α (bottom)", fmt_num(r.alpha_bottom, 5)),
            ("Relative volatility α (geometric mean)", fmt_num(r.alpha_avg, 5)),
            ("Feed thermal condition q", fmt_num(r.q, 5)),
            ("Minimum stages Nmin (Fenske)", fmt_num(r.n_min, 5)),
            ("Minimum reflux Rmin (Underwood)", fmt_num(r.r_min, 5)),
            ("Reflux ratio R", fmt_num(r.r, 5)),
            ("Theoretical stages N (Gilliland)", fmt_num(r.n_theoretical, 5)),
            ("  rectifying / stripping (Kirkbride)",
             f"{r.n_rect:.2f} / {r.n_strip:.2f}"),
            ("Column stages incl. condenser + reboiler", str(r.n_stages_column)),
            ("Feed stage (column numbering)", str(r.feed_stage_column)),
            (f"Distillate rate [{um.label('molarflow')}]", um.fmt("molarflow", r.D)),
            (f"Bottoms rate [{um.label('molarflow')}]", um.fmt("molarflow", r.B)),
            (f"x {n[r.lk]} in distillate", fmt_num(r.xD[r.lk], 5)),
            (f"x {n[r.lk]} in bottoms", fmt_num(r.xB[r.lk], 5)),
            (f"Top temperature [{T}]", um.fmt("temperature", r.T_top)),
            (f"Bottom temperature [{T}]", um.fmt("temperature", r.T_bottom)),
        ]
        self.res_tbl.setRowCount(len(rows))
        for i, (a, b) in enumerate(rows):
            self.res_tbl.setItem(i, 0, _ro_item(a, Qt.AlignLeft | Qt.AlignVCenter))
            self.res_tbl.setItem(i, 1, _ro_item(b))

    def apply(self):
        r = self.result
        if r is None:
            return
        c = self.case.column
        c.n_stages = r.n_stages_column
        c.feed_stage = r.feed_stage_column
        self.case.specs = [Spec("reflux_ratio", r.r), Spec("distillate_rate", r.D)]
        self.message.emit(f"Applied shortcut design: {c.n_stages} stages, feed stage "
                          f"{c.feed_stage}, R = {r.r:.4g}, D = {r.D:.4g} kmol/h")
        self.applied.emit()
        self._changed()
