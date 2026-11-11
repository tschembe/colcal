"""GUI smoke tests (run headless with QT_QPA_PLATFORM=offscreen)."""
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
