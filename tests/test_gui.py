"""GUI smoke tests (run headless with QT_QPA_PLATFORM=offscreen)."""
import math
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from cheminglab.gui import style
from cheminglab.gui.main_window import MainWindow
from cheminglab.unitops.column import Spec


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    style.apply(a)
    return a


def pump(ms=50):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def run_and_wait(w):
    w.run()
    for _ in range(300):
        pump(50)
        if w.thread is None:
            return
    raise TimeoutError


@pytest.fixture
def win(app, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)
    w = MainWindow()
    yield w
    w.dirty = False
    w.close()


def test_default_run(win):
    run_and_wait(win)
    assert win.result is not None and win.result.converged
    assert win.p_res.streams.rowCount() > 5
    assert win.p_res.stages.rowCount() == win.case.column.n_stages


def test_change_components_and_purity_specs(win):
    win.p_comp.combos[0].setCurrentText("n-Hexane")
    win.p_comp.combos[1].setCurrentText("n-Octane")
    assert win.case.components == ["n-Hexane", "n-Octane"]
    win.case.specs = [Spec("dist_molefrac", 0.98, 0), Spec("bott_molefrac", 0.02, 0)]
    win.p_spec.load(win.case)
    run_and_wait(win)
    assert win.result.converged
    assert abs(win.result.distillate.z[0] - 0.98) < 1e-6


def test_same_component_rejected(win):
    win.p_comp.combos[1].setCurrentText("Benzene")
    assert win.case.components == ["Benzene", "Toluene"]


def test_shortcut_apply_then_units(win):
    win.run_shortcut()
    assert win.p_short.result is not None
    win.p_short.apply()
    assert win.case.column.n_stages == win.p_short.result.n_stages_column
    run_and_wait(win)
    win.set_units("Field")
    assert "lbmol/h" in win.p_res.streams.item(3, 0).text()


def test_bad_input_reports_error(win):
    win.case.feed.z = [0.5, 0.7]
    run_and_wait(win)
    assert win.result is None
    assert "ERROR" in win.msg.toPlainText()


def test_databank_pair_switches_to_nrtl_and_shows_azeotrope(win):
    win.p_comp.combos[0].setCurrentText("Ethanol")
    win.p_comp.combos[1].setCurrentText("Water")
    assert win.case.thermo_model == "nrtl"
    assert win.p_comp.g_nrtl.isVisibleTo(win.p_comp)
    assert "minimum-boiling" in win.p_comp.azeo.text()


def test_ideal_model_on_polar_pair_warns(win):
    win.p_comp.combos[0].setCurrentText("Ethanol")
    win.p_comp.combos[1].setCurrentText("Water")
    win.p_comp.model.setCurrentIndex(0)          # back to ideal
    assert win.case.thermo_model == "ideal"
    assert "non-ideal" in win.p_comp.warn.text()
    assert "None" in win.p_comp.azeo.text()      # ideal model cannot predict it


def test_editing_nrtl_parameter_marks_user_source(win):
    win.p_comp.combos[0].setCurrentText("Ethanol")
    win.p_comp.combos[1].setCurrentText("Water")
    e = win.p_comp.p_edit["alpha"]
    e.edit.setText("0.25")
    e._commit()
    assert win.case.nrtl["alpha"] == 0.25
    assert "user" in win.p_comp.p_src.text()
    win.p_comp._reset_params()
    assert win.case.nrtl["alpha"] == 0.3


# ----------------------------------------------- input / calculated / required
def test_feed_calculated_field_follows_mode(win):
    f = win.p_feed
    assert f.T.is_calculated() and not f.vf.is_calculated()     # default: P + vf given
    assert f.T.edit.property("role") == "calc" and f.T.edit.isReadOnly()
    assert abs(f.T.value() - 365.26) < 0.1                      # bubble point shown
    f.rb_tp.setChecked(True)
    assert f.vf.is_calculated() and not f.T.is_calculated()
    assert f.T.edit.property("role") == "input"
    assert win.case.feed.mode == "TP" and win.case.feed.T is not None


def test_blank_case_marks_required_and_blocks_run(win):
    win.dirty = False
    win.file_new()
    assert win.p_feed.flow.edit.property("role") == "missing"
    assert win.p_col.ptop.edit.property("role") == "missing"
    labels = [win.pages.tabText(i) for i in range(win.pages.count())]
    assert "Feed *" in labels and "Column *" in labels and "Specifications *" in labels
    win.run()
    assert win.thread is None and win.result is None
    assert "Required input is missing" in win.msg.toPlainText()


def test_filling_required_inputs_clears_marks_and_runs(win):
    win.dirty = False
    win.file_new()

    def enter(edit, text):
        edit.edit.setText(text)
        edit._commit()
    enter(win.p_feed.flow, "100")
    enter(win.p_feed.P, "101.325")
    enter(win.p_feed.vf, "0")
    win.p_feed.table.item(0, 0).setText("0.5")
    enter(win.p_col.ptop, "101.325")
    enter(win.p_spec.val[0], "2")
    enter(win.p_spec.val[1], "50")
    assert win.case.missing() == []
    assert not any(win.pages.tabText(i).endswith("*") for i in range(win.pages.count()))
    assert win.p_feed.flow.edit.property("role") == "input"
    run_and_wait(win)
    assert win.result is not None and win.result.converged


def test_exchangers_page_sizes_after_run_and_updates_live(win):
    hx = win.p_hx
    assert hx.c_out["area"].value() is None                     # nothing before a run
    run_and_wait(win)
    a0 = hx.c_out["area"].value()
    assert a0 > 0 and hx.r_out["steam_mass"].value() > 0
    assert hx.c_out["area"].edit.property("role") == "calc"
    assert hx.c_in["U"].edit.property("role") == "input"
    hx.c_in["U"].edit.setText("400")                            # halve U -> double area
    hx.c_in["U"]._commit()
    assert abs(hx.c_out["area"].value() / a0 - 2.0) < 1e-9
    assert win.result is not None                               # column solution kept
    assert "Condenser area" in "".join(
        win.p_res.summary.item(i, 0).text() for i in range(win.p_res.summary.rowCount()))


def test_results_values_are_blue(win):
    run_and_wait(win)
    assert win.p_res.streams.item(0, 1).foreground().color().name() == "#0000c0"


# ----------------------------------------------------------------- design tab
def design_and_wait(w):
    w.run_design()
    for _ in range(600):
        pump(50)
        if w.thread is None:
            return
    raise TimeoutError


def test_design_tab_designs_without_touching_the_case(win):
    n0, specs0 = win.case.column.n_stages, list(win.case.specs)
    design_and_wait(win)
    d = win.p_design.result
    assert d is not None and d.column.converged
    assert win.result is None                               # not applied yet
    assert win.case.column.n_stages == n0 and win.case.specs == specs0
    assert win.p_design.btn_use.isEnabled()
    assert win.p_design.table.rowCount() > 10
    assert win.p_design.table.item(3, 2).foreground().color().name() == "#0000c0"


def test_apply_design_sets_column_and_specs_and_reproduces(win):
    design_and_wait(win)
    d = win.p_design.result
    win._apply_design()
    c = win.case.column
    assert (c.n_stages, c.feed_stage) == (d.n_stages, d.feed_stage)
    assert win.p_col.n.value() == d.n_stages                # an ordinary input now
    assert [s.kind for s in win.case.specs] == ["dist_molefrac", "bott_molefrac"]
    assert win.result is d.column                           # its solution is shown
    run_and_wait(win)                                       # F5 reproduces the design
    assert win.result.converged
    assert abs(win.result.R / d.column.R - 1) < 1e-5


def test_design_needs_targets_not_specifications(win):
    win.dirty = False
    win.file_new()
    for e, t in ((win.p_feed.flow, "100"), (win.p_feed.P, "101.325"), (win.p_feed.vf, "0"),
                 (win.p_col.ptop, "101.325")):
        e.edit.setText(t)
        e._commit()
    win.p_feed.table.item(0, 0).setText("0.5")
    win.p_design.top_val.edit.setText("")
    win.p_design.top_val._commit()
    assert win.p_design.top_val.edit.property("role") == "missing"
    win.run_design()
    assert win.thread is None and "Design: distillate target" in win.msg.toPlainText()
    win.p_design.top_val.edit.setText("0.95")
    win.p_design.top_val._commit()
    design_and_wait(win)                                    # specs still empty: fine
    assert win.p_design.result is not None


# -------------------------------------------------------------------- sizing tab
def test_sizing_tab_after_run_and_live_inputs(win):
    sz = win.p_size
    assert sz.sizing is None and sz.outs["height"].value() is None
    run_and_wait(win)
    s = sz.sizing
    assert s is not None and sz.outs["diameter_selected"].value() == s.diameter_selected
    assert sz.outs["height"].edit.property("role") == "calc"            # blue
    assert sz.eff.edit.property("role") == "calc"                       # O'Connell
    assert sz.table.rowCount() == win.case.column.n_stages - 2
    sz.ins["tray_spacing"].edit.setText("0.45")                         # live update
    sz.ins["tray_spacing"]._commit()
    assert win.case.sizing.tray_spacing == 0.45 and win.result is not None
    assert sz.sizing.diameter > s.diameter
    assert any("Ø" in t for t in win.flowsheet.labels["column"])
    rows = [win.p_res.summary.item(i, 0).text() for i in range(win.p_res.summary.rowCount())]
    assert any("Column diameter" in r for r in rows)


def test_sizing_user_efficiency(win):
    run_and_wait(win)
    sz = win.p_size
    e_oc = sz.sizing.efficiency_oconnell
    sz.eff_mode.setCurrentIndex(1)                                      # user value
    assert sz.eff.edit.property("role") == "input"
    assert win.case.sizing.efficiency == pytest.approx(e_oc)            # starts from it
    sz.eff.edit.setText("0.8")
    sz.eff._commit()
    assert sz.sizing.efficiency == 0.8
    assert sz.sizing.n_trays_actual == math.ceil(18 / 0.8)
    sz.eff_mode.setCurrentIndex(0)
    assert win.case.sizing.efficiency is None and sz.eff.is_calculated()


def test_design_table_shows_column_size(win):
    design_and_wait(win)
    t = win.p_design.table
    labels = [t.item(i, 0).text() for i in range(t.rowCount())]
    assert any(lbl.startswith("Column diameter") for lbl in labels)
    assert any(lbl.startswith("Column height") for lbl in labels)
