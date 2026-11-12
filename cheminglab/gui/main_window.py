"""Main application window."""
from __future__ import annotations

import copy
import os
import time

from PySide6.QtCore import QObject, QThread, Qt, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDockWidget, QFileDialog, QLabel, QMainWindow,
    QMessageBox, QPlainTextEdit, QSplitter, QStyle, QTabWidget, QWidget,
)

from .. import __version__
from ..case import Case
from ..unitops.column import simulate
from ..unitops.design import design_column
from .design import DesignPanel
from .exchangers import ExchangersPanel
from .flowsheet import FlowsheetView
from .panels import ColumnPanel, ComponentsPanel, FeedPanel, ShortcutPanel, SpecsPanel
from .plots import ProfilesPanel
from .results import ResultsPanel
from .sizing import SizingPanel
from .widgets import UnitManager, fmt_num

APP_NAME = "ColCal"
FILE_FILTER = "ColCal case (*.clab);;All files (*)"


class SolverWorker(QObject):
    """Runs `fn(*args, log=...)` off the GUI thread (simulation or design)."""
    log = Signal(str)
    finished = Signal(object, float)
    failed = Signal(str)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs

    def run(self):
        t0 = time.perf_counter()
        try:
            res = self.fn(*self.args, log=self.log.emit, **self.kwargs)
        except Exception as exc:  # noqa: BLE001 - report any solver failure
            self.failed.emit(f"{type(exc).__name__}: {exc}")
            return
        self.finished.emit(res, time.perf_counter() - t0)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.um = UnitManager("SI")
        self.case = Case()
        self.path = None
        self.dirty = False
        self.thread = None
        self.result = None
        self.thermo = None

        self._build_ui()
        self._build_actions()
        self.load_case(Case(), None)
        self.resize(1280, 820)
        self.log(f"{APP_NAME} {__version__} ready. Default case: benzene / toluene at 1 atm.")

    # ================================================================ UI build
    def _build_ui(self):
        self.flowsheet = FlowsheetView()
        self.flowsheet.clicked.connect(self._on_flowsheet_click)

        self.pages = QTabWidget()
        self.p_comp = ComponentsPanel(self.um)
        self.p_feed = FeedPanel(self.um)
        self.p_col = ColumnPanel(self.um)
        self.p_spec = SpecsPanel(self.um)
        self.p_short = ShortcutPanel(self.um)
        self.p_design = DesignPanel(self.um)
        self.p_hx = ExchangersPanel(self.um)
        self.p_size = SizingPanel(self.um)
        self.p_res = ResultsPanel(self.um)
        self.p_prof = ProfilesPanel(self.um)
        for w, t in ((self.p_comp, "Components"), (self.p_feed, "Feed"),
                     (self.p_col, "Column"), (self.p_spec, "Specifications"),
                     (self.p_short, "Shortcut"), (self.p_design, "Design"),
                     (self.p_hx, "Exchangers"), (self.p_size, "Sizing"),
                     (self.p_res, "Results"), (self.p_prof, "Profiles")):
            self.pages.addTab(w, t)
        for p in (self.p_comp, self.p_feed, self.p_col, self.p_spec, self.p_short):
            p.edited.connect(self._on_edited)
            p.message.connect(self.log)
        # design targets are not simulation inputs: editing them keeps the results
        self.p_design.edited.connect(self._on_design_edited)
        self.p_design.message.connect(self.log)
        self.p_design.runRequested.connect(self.run_design)
        self.p_design.applyRequested.connect(self._apply_design)
        # utility inputs do not invalidate the column solution
        self.p_hx.edited.connect(self._on_utility_edited)
        self.p_hx.message.connect(self.log)
        self.p_hx.sized.connect(self._on_sized)
        self.p_size.edited.connect(self._on_utility_edited)
        self.p_size.message.connect(self.log)
        self.p_size.sized.connect(self._on_sized)
        self.p_comp.componentsChanged.connect(self._on_components_changed)
        self.p_comp.thermoChanged.connect(self._on_thermo_changed)
        self.p_feed.edited.connect(self.p_comp.refresh_table)   # azeotrope at feed P
        self.p_short.applied.connect(self._on_shortcut_applied)

        split = QSplitter(Qt.Horizontal)
        split.addWidget(self.flowsheet)
        split.addWidget(self.pages)
        split.setStretchFactor(0, 2)
        split.setStretchFactor(1, 3)
        split.setSizes([480, 800])
        self.setCentralWidget(split)

        self.msg = QPlainTextEdit()
        self.msg.setReadOnly(True)
        self.msg.setMaximumBlockCount(2000)
        dock = QDockWidget("Messages", self)
        dock.setObjectName("messages")
        dock.setWidget(self.msg)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable)
        self.addDockWidget(Qt.BottomDockWidgetArea, dock)
        self.resizeDocks([dock], [130], Qt.Vertical)

        sb = self.statusBar()
        self.st_state = QLabel("Not solved")
        self.st_units = QLabel()
        sb.addWidget(QLabel(" Ready "), 1)
        # colour legend: where does a number come from?
        for text, role, tip in (
                ("Input", "legend-input", "Black: entered by you"),
                ("Calculated", "legend-calc", "Blue: calculated by the program"),
                ("Required", "legend-missing", "Yellow: required input still empty")):
            lg = QLabel(text)
            lg.setProperty("role", role)
            lg.setToolTip(tip)
            sb.addPermanentWidget(lg)
        sb.addPermanentWidget(self.st_state)
        sb.addPermanentWidget(self.st_units)

    def _build_actions(self):
        sty = self.style()
        A = lambda text, slot, key=None, icon=None: self._action(text, slot, key, icon)
        self.a_new = A("&New", self.file_new, QKeySequence.New, sty.standardIcon(QStyle.SP_FileIcon))
        self.a_example = A("New from &example", self.file_new_example)
        self.a_open = A("&Open...", self.file_open, QKeySequence.Open,
                        sty.standardIcon(QStyle.SP_DialogOpenButton))
        self.a_save = A("&Save", self.file_save, QKeySequence.Save,
                        sty.standardIcon(QStyle.SP_DialogSaveButton))
        self.a_saveas = A("Save &As...", self.file_save_as, QKeySequence.SaveAs)
        self.a_export = A("&Export results (CSV)...", self.file_export)
        self.a_quit = A("E&xit", self.close, QKeySequence.Quit)
        self.a_run = A("&Run", self.run, "F5", sty.standardIcon(QStyle.SP_MediaPlay))
        self.a_short = A("&Shortcut design (FUG)", self.run_shortcut, "F6",
                         sty.standardIcon(QStyle.SP_FileDialogDetailedView))
        self.a_design = A("&Design column", self.run_design, "F7",
                          sty.standardIcon(QStyle.SP_FileDialogContentsView))
        self.a_reset = A("Re&set results", self.reset_results, None,
                         sty.standardIcon(QStyle.SP_BrowserReload))
        self.a_about = A("&About", self.about)

        mb = self.menuBar()
        m = mb.addMenu("&File")
        for a in (self.a_new, self.a_example, self.a_open, self.a_save, self.a_saveas, None,
                  self.a_export, None, self.a_quit):
            m.addSeparator() if a is None else m.addAction(a)
        m = mb.addMenu("&Simulation")
        for a in (self.a_run, self.a_short, self.a_design, None, self.a_reset):
            m.addSeparator() if a is None else m.addAction(a)
        m = mb.addMenu("&View")
        self.unit_actions = {}
        for us in ("SI", "Field"):
            a = QAction(f"{us} units", self, checkable=True)
            a.triggered.connect(lambda _c, us=us: self.set_units(us))
            m.addAction(a)
            self.unit_actions[us] = a
        m = mb.addMenu("&Help")
        m.addAction(self.a_about)

        tb = self.addToolBar("Main")
        tb.setObjectName("main_toolbar")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        for a in (self.a_new, self.a_open, self.a_save, None, self.a_run, self.a_short,
                  self.a_design, self.a_reset, None):
            tb.addSeparator() if a is None else tb.addAction(a)
        tb.addWidget(QLabel(" Units: "))
        self.units_cb = QComboBox()
        self.units_cb.addItems(["SI", "Field"])
        self.units_cb.currentTextChanged.connect(self.set_units)
        tb.addWidget(self.units_cb)

    def _action(self, text, slot, key, icon):
        a = QAction(text, self)
        if icon is not None:
            a.setIcon(icon)
        if key is not None:
            a.setShortcut(key)
        a.triggered.connect(slot)
        return a

    # ============================================================= case state
    def load_case(self, case: Case, path):
        self.case = case
        self.path = path
        self.um.set(case.units)
        self.units_cb.blockSignals(True)
        self.units_cb.setCurrentText(case.units)
        self.units_cb.blockSignals(False)
        for p in (self.p_comp, self.p_feed, self.p_col, self.p_spec, self.p_short,
                  self.p_design, self.p_hx, self.p_size):
            p.load(case)
        self.reset_results(quiet=True)
        self._update_tabs()
        self._update_flowsheet()
        self._update_units_label()
        self.set_dirty(False)

    def set_dirty(self, d: bool):
        self.dirty = d
        name = os.path.basename(self.path) if self.path else "Untitled"
        self.setWindowTitle(f"{APP_NAME} - [{name}{' *' if d else ''}]")

    def _update_tabs(self):
        """Tab label colours: red = required input missing, blue = calculated pages."""
        incomplete = {page for page, _ in self.case.missing()}
        if self.p_hx.missing():
            incomplete.add("Exchangers")
        if self.p_size.missing():
            incomplete.add("Sizing")
        bar = self.pages.tabBar()
        for i in range(self.pages.count()):
            name = self.pages.tabText(i).rstrip(" *")
            if name in ("Results", "Profiles"):
                color, label = QColor("#0000c0"), name
            elif name in incomplete:
                color, label = QColor("#c00000"), name + " *"
            else:
                color, label = QColor("#000000"), name
            bar.setTabTextColor(i, color)
            if self.pages.tabText(i) != label:
                self.pages.setTabText(i, label)
            bar.setTabToolTip(i, "Required input missing on this page"
                              if name in incomplete else "")

    def _on_utility_edited(self):
        self.set_dirty(True)
        self._update_tabs()

    def _on_design_edited(self):
        self.set_dirty(True)
        self.p_design.mark_stale()
        self._update_tabs()

    def _on_sized(self):
        self.p_res.set_exchangers(self.p_hx.cond, self.p_hx.reb)
        self.p_res.set_sizing(self.p_size.sizing)
        self.p_design.refresh_sizing()
        self._update_flow_labels()

    def _on_edited(self):
        self.set_dirty(True)
        self._update_flowsheet()
        self._update_tabs()
        self.p_design.mark_stale()
        if self.result is not None:
            self.p_res.mark_stale()
            self.st_state.setText("Inputs changed – rerun")

    def _on_components_changed(self):
        self.p_feed.load_components()
        self.p_spec.load_components()
        self.p_design.load_components()
        self.p_short.update_keys()
        self.reset_results(quiet=True)
        self.log(f"Components set to {self.case.components[0]} / {self.case.components[1]}.")

    def _on_thermo_changed(self):
        self.p_feed.recalc()
        self.p_design.load_components()
        self.p_short.update_keys()
        self.reset_results(quiet=True)
        self.log(f"Property method: {self.case.thermo().name}.")

    def _on_shortcut_applied(self):
        self.p_col.load(self.case)
        self.p_spec.load(self.case)
        self._update_flowsheet()
        self._update_tabs()

    def _apply_design(self):
        """Copy the design into the simulation case and show its rigorous solution."""
        dres = self.p_design.result
        if dres is None:
            return
        c = self.case.column
        c.n_stages, c.feed_stage = dres.n_stages, dres.feed_stage
        self.case.specs = dres.targets.specs(dres.lk, dres.hk)
        self.p_col.load(self.case)
        self.p_spec.load(self.case)
        self._update_flowsheet()
        self._update_tabs()
        self.set_dirty(True)
        self.thermo = self.case.thermo()
        self.log(f"Applied design: {c.n_stages} stages, feed stage {c.feed_stage}, "
                 "specifications = product targets.")
        # this is exactly the simulation case now: its solution is the current result
        self._show_result(dres.column)

    def _update_flowsheet(self):
        c = self.case.column
        self.flowsheet.set_column(c.n_stages, c.feed_stage, c.condenser)

    def set_units(self, uset):
        self.case.units = uset
        self.um.set(uset)
        if self.units_cb.currentText() != uset:
            self.units_cb.setCurrentText(uset)
        self._update_units_label()
        self._update_flow_labels()

    def _update_units_label(self):
        self.st_units.setText(f"Units: {self.um.uset}")
        for us, a in self.unit_actions.items():
            a.setChecked(us == self.um.uset)

    def _on_flowsheet_click(self, key):
        page = {"feed": self.p_feed, "column": self.p_col, "condenser": self.p_hx,
                "reboiler": self.p_hx, "distillate": self.p_res, "bottoms": self.p_res}[key]
        self.pages.setCurrentWidget(page)
        if page is self.p_res:
            self.p_res.tabs.setCurrentIndex(1)
        self.flowsheet.select(key)

    def log(self, text):
        self.msg.appendPlainText(f"> {text}")

    # ============================================================ simulation
    def run(self):
        """Simulate the column (F5)."""
        inputs = self._inputs(self.case.missing())
        if inputs is None:
            return
        thermo, feed = inputs
        cfg = copy.deepcopy(self.case.column)
        specs = copy.deepcopy(self.case.specs)
        self.log("Run: " + ", ".join(f"{s.describe(self.case.components)} = "
                                     f"{fmt_num(s.value, 6)}" for s in specs))
        self._start(SolverWorker(simulate, thermo, feed, cfg, specs), self._on_solved,
                    thermo, "Solving...")

    def run_design(self):
        """Design the column from the product targets (F7, Design tab)."""
        self.pages.setCurrentWidget(self.p_design)
        inputs = self._inputs(self.case.missing_for_design())
        if inputs is None:
            return
        thermo, feed = inputs
        c, t = self.case.column, copy.deepcopy(self.case.design)
        self.log(f"Design: {t.top_kind.replace('_', ' ')} = {fmt_num(t.top_value, 6)}, "
                 f"{t.bott_kind.replace('_', ' ')} = {fmt_num(t.bott_value, 6)}, "
                 f"R/Rmin = {fmt_num(t.r_factor, 4)}")
        self._start(SolverWorker(design_column, thermo, feed, t, c.condenser, c.p_top,
                                 c.dp_stage), self._on_designed, None, "Designing...")

    def _inputs(self, missing):
        """(thermo, feed) if the run can start, else report why and return None."""
        if self.thread is not None:
            return None
        if missing:
            self._fail("Required input is missing (yellow fields):\n  • "
                       + "\n  • ".join(f"{page}: {what}" for page, what in missing))
            for i in range(self.pages.count()):
                if self.pages.tabText(i).rstrip(" *") == missing[0][0]:
                    self.pages.setCurrentIndex(i)
            return None
        try:
            thermo = self.case.thermo()
            return thermo, self.case.feed_stream(thermo)
        except Exception as exc:  # noqa: BLE001
            self._fail(str(exc))
            return None

    def _start(self, worker, done, thermo, state):
        if thermo is not None:
            self.thermo = thermo
        self.st_state.setText(state)
        for w in (self.a_run, self.a_design, self.p_design.btn_run):
            w.setEnabled(False)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        self.worker = worker
        self.thread = QThread(self)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.log.connect(self.log)
        self.worker.finished.connect(done)
        self.worker.failed.connect(self._fail)
        self.worker.finished.connect(self.thread.quit)
        self.worker.failed.connect(self.thread.quit)
        self.thread.finished.connect(self._thread_done)
        self.thread.start()

    def _thread_done(self):
        self.thread.deleteLater()
        self.worker.deleteLater()
        self.thread = None
        for w in (self.a_run, self.a_design, self.p_design.btn_run):
            w.setEnabled(True)
        if QApplication.overrideCursor() is not None:
            QApplication.restoreOverrideCursor()

    def _on_designed(self, dres, dt):
        self.st_state.setText("Designed – not applied")
        for m in dres.column.messages:
            self.log(m)
        self.log(f"Design finished in {dt:.1f} s: {dres.n_stages} stages, feed stage "
                 f"{dres.feed_stage}, R = {dres.column.R:.4g}. Press 'Apply to column' "
                 "to use it.")
        self.p_design.set_result(dres)
        self.pages.setCurrentWidget(self.p_design)

    def _on_solved(self, res, dt):
        for m in res.messages:
            self.log(m)
        self.log(f"Solved in {dt:.2f} s: R = {res.R:.4g}, D = {res.D:.4g} kmol/h, "
                 f"Qc = {res.Qc:.4g} kW, Qr = {res.Qr:.4g} kW, MESH residual "
                 f"{res.mesh_residual:.1e}")
        self._show_result(res)
        self.pages.setCurrentWidget(self.p_res)

    def _show_result(self, res):
        self.result = res
        names = self.case.components
        self.p_res.set_result(res, names, self.thermo.mw, self.thermo.name)
        self.p_prof.set_result(res, names, self.thermo)
        self.p_hx.set_result(res)
        self.p_size.set_result(res, self.thermo)
        self.st_state.setText("Converged" if res.converged else "NOT converged")
        self._update_flow_labels()

    def _update_flow_labels(self):
        r = self.result
        if r is None or self.thermo is None:
            self.flowsheet.set_labels({})
            return
        um = self.um
        A = um.label("area")
        cond, reb = self.p_hx.cond, self.p_hx.reb
        c_extra = ([f"A = {um.fmt('area', cond.area, 4)} {A}"]
                   if cond is not None and cond.area is not None else [])
        r_extra = ([f"A = {um.fmt('area', reb.area, 4)} {A}"]
                   if reb is not None and reb.area is not None else [])
        sz = self.p_size.sizing
        col = ([f"Ø {um.fmt('length', sz.diameter_selected, 3)} {um.label('length')}, "
                f"H {um.fmt('length', sz.height, 3)} {um.label('length')}",
                f"{sz.n_trays_actual} actual trays"] if sz is not None else [])
        i = 0 if self.thermo.tb[0] < self.thermo.tb[1] else 1
        n = self.case.components[i]
        T, F, Q = um.label("temperature"), um.label("molarflow"), um.label("duty")

        def s_lbl(s):
            return [f"{um.fmt('molarflow', s.flow, 4)} {F}",
                    f"{um.fmt('temperature', s.T, 4)} {T}",
                    f"x {n[:8]} = {s.z[i]:.4f}"]
        self.flowsheet.set_labels({
            "feed": s_lbl(r.feed),
            "distillate": s_lbl(r.distillate),
            "bottoms": s_lbl(r.bottoms),
            "condenser": [f"Qc = {um.fmt('duty', r.Qc, 4)} {Q}", f"R = {r.R:.4g}"] + c_extra,
            "reboiler": [f"Qr = {um.fmt('duty', r.Qr, 4)} {Q}"] + r_extra,
            "column": col,
        })

    def _fail(self, msg):
        self.log(f"ERROR: {msg}")
        self.st_state.setText("Error")
        QMessageBox.warning(self, APP_NAME, msg)

    def reset_results(self, quiet=False):
        self.result = None
        self.p_res.clear()
        self.p_prof.clear()
        self.p_hx.clear()
        self.p_size.clear()
        self.flowsheet.set_labels({})
        self.st_state.setText("Not solved")
        if not quiet:
            self.log("Results cleared.")

    def run_shortcut(self):
        self.pages.setCurrentWidget(self.p_short)
        self.p_short.calculate()

    # ================================================================== files
    def _maybe_save(self) -> bool:
        if not self.dirty:
            return True
        r = QMessageBox.question(self, APP_NAME, "The case has been modified.\nSave changes?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.file_save()
        return r == QMessageBox.Discard

    def file_new(self):
        if self._maybe_save():
            self.load_case(Case.blank(), None)
            self.pages.setCurrentWidget(self.p_comp)
            self.log("New blank case. Yellow fields are required; pages with missing "
                     "input are marked with a red *.")

    def file_new_example(self):
        if self._maybe_save():
            self.load_case(Case(), None)
            self.log("Example case loaded: benzene / toluene at 1 atm.")

    def file_open(self):
        if not self._maybe_save():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open case", "", FILE_FILTER)
        if not path:
            return
        try:
            case = Case.load(path)
        except Exception as exc:  # noqa: BLE001
            self._fail(f"Could not open '{path}': {exc}")
            return
        self.load_case(case, path)
        self.log(f"Opened {path}")

    def file_save(self) -> bool:
        if self.path is None:
            return self.file_save_as()
        try:
            self.case.save(self.path)
        except OSError as exc:
            self._fail(f"Could not save: {exc}")
            return False
        self.set_dirty(False)
        self.log(f"Saved {self.path}")
        return True

    def file_save_as(self) -> bool:
        path, _ = QFileDialog.getSaveFileName(self, "Save case as", self.path or "case.clab",
                                              FILE_FILTER)
        if not path:
            return False
        if not os.path.splitext(path)[1]:
            path += ".clab"
        self.path = path
        return self.file_save()

    def file_export(self):
        if self.result is None:
            self._fail("No results to export. Run the simulation first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export results", "results.csv",
                                              "CSV files (*.csv)")
        if path:
            self.p_res.export_csv(path)
            self.log(f"Results exported to {path}")

    def about(self):
        QMessageBox.about(self, f"About {APP_NAME}", f"""
<b>{APP_NAME} {__version__}</b> — Column Calculator<br>Binary distillation column simulation and design.<br><br>
<b>Thermodynamics:</b> ideal (Raoult's law) or NRTL activity coefficients
(modified Raoult's law, excess enthalpy included); Antoine vapour pressure,
constant liquid Cp, Watson heat of vaporisation.<br>
<b>Shortcut:</b> Fenske – Underwood – Gilliland (Molokanov) – Kirkbride.<br>
<b>Rigorous:</b> equilibrium-stage MESH model. Wang–Henke bubble-point method,
with a simultaneous Newton (Naphtali–Sandholm style) solver, NRTL homotopy and
distillate-rate continuation for difficult non-ideal columns. Spec pairs are met
by an outer search on reflux ratio and distillate rate.
""")

    def closeEvent(self, ev):
        if self.thread is not None:
            ev.ignore()
            return
        if self._maybe_save():
            ev.accept()
        else:
            ev.ignore()
