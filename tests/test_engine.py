import numpy as np
import pytest

from cheminglab.case import Case
from cheminglab.core.stream import Stream
from cheminglab.core.thermo import IdealThermo
from cheminglab.unitops.column import ColumnConfig, ColumnError, Spec, simulate
from cheminglab.unitops.shortcut import feed_q, shortcut

P_ATM = 101.325


@pytest.fixture
def bt():
    return IdealThermo(["Benzene", "Toluene"])


@pytest.fixture
def feed(bt):
    return Stream.from_PVF("F", bt, 100.0, [0.5, 0.5], P_ATM, 0.0)


# ------------------------------------------------------------------ thermo
def test_normal_boiling_points(bt):
    # Antoine constants must reproduce the tabulated normal boiling points
    assert np.allclose(bt.tsat(P_ATM), bt.tb, atol=0.3)


def test_bubble_dew_consistency(bt):
    z = np.array([0.3, 0.7])
    tb = bt.bubble_T(z, P_ATM)[0]
    td = bt.dew_T(z, P_ATM)[0]
    assert tb < td
    assert np.isclose(np.sum(bt.K(tb, P_ATM) * z), 1.0, atol=1e-9)
    assert np.isclose(np.sum(z / bt.K(td, P_ATM)), 1.0, atol=1e-9)


def test_flash_regions(bt):
    z = np.array([0.5, 0.5])
    assert bt.flash_TP(z, 300.0, P_ATM)[0] == 0.0
    assert bt.flash_TP(z, 420.0, P_ATM)[0] == 1.0
    beta, x, y = bt.flash_TP(z, 368.0, P_ATM)
    assert 0 < beta < 1
    assert np.allclose(beta * y + (1 - beta) * x, z, atol=1e-10)
    T, x, y = bt.flash_PVF(z, P_ATM, 0.4)
    assert np.allclose(0.4 * y + 0.6 * x, z, atol=1e-10)


def test_feed_q(bt):
    assert np.isclose(feed_q(bt, Stream.from_PVF("F", bt, 1, [0.5, 0.5], P_ATM, 0.0)), 1.0)
    assert np.isclose(feed_q(bt, Stream.from_PVF("F", bt, 1, [0.5, 0.5], P_ATM, 1.0)), 0.0)
    assert feed_q(bt, Stream.from_TP("F", bt, 1, [0.5, 0.5], 330.0, P_ATM)) > 1.0


# ---------------------------------------------------------------- shortcut
def test_shortcut_textbook(bt, feed):
    r = shortcut(bt, feed, P_ATM, P_ATM, 0, 1, 0.95, 0.95, 1.3)
    assert 2.3 < r.alpha_avg < 2.6          # benzene/toluene alpha ~ 2.4-2.5
    assert 6.0 < r.n_min < 7.0               # ln(19^2)/ln(2.48)
    assert 1.0 < r.r_min < 1.3
    assert r.n_theoretical > r.n_min
    assert 2 <= r.feed_stage_column < r.n_stages_column


# ---------------------------------------------------------------- rigorous
def _balances(res):
    F, D, B = res.feed, res.distillate, res.bottoms
    comp = F.flow * F.z - D.flow * D.z - B.flow * B.z
    energy = F.flow * F.h / 3600 + res.Qr - res.Qc - D.flow * D.h / 3600 - B.flow * B.h / 3600
    return np.abs(comp).max(), abs(energy)


@pytest.mark.parametrize("specs", [
    [Spec("reflux_ratio", 1.5), Spec("distillate_rate", 50.0)],
    [Spec("dist_molefrac", 0.95, 0), Spec("bott_molefrac", 0.05, 0)],
    [Spec("reflux_ratio", 2.0), Spec("dist_recovery", 0.99, 0)],
    [Spec("boilup_ratio", 3.0), Spec("bottoms_rate", 50.0)],
    [Spec("reboiler_duty", 1200.0), Spec("distillate_rate", 50.0)],
    [Spec("bott_recovery", 0.98, 1), Spec("condenser_duty", 1500.0)],
])
def test_specs_met_and_balances_close(bt, feed, specs):
    res = simulate(bt, feed, ColumnConfig(16, 9, "total", P_ATM, 0.0), specs)
    assert res.converged, res.messages
    assert res.mesh_residual < 1e-8
    for spec, achieved in res.spec_report:
        assert np.isclose(achieved, spec.value, rtol=1e-5), (spec, achieved)
    m, e = _balances(res)
    assert m < 1e-8 and e < 1e-6


def test_matches_shortcut_reasonably(bt, feed):
    sc = shortcut(bt, feed, P_ATM, P_ATM, 0, 1, 0.95, 0.95, 1.3)
    res = simulate(bt, feed, ColumnConfig(sc.n_stages_column, sc.feed_stage_column),
                   [Spec("reflux_ratio", sc.r), Spec("distillate_rate", sc.D)])
    # Gilliland is approximate: the rigorous purity should be near the design target
    assert abs(res.distillate.z[0] - 0.95) < 0.02


def test_partial_condenser_and_pressure_drop(bt, feed):
    cfg = ColumnConfig(15, 8, "partial", 120.0, 0.7)
    res = simulate(bt, feed, cfg, [Spec("reflux_ratio", 2.5), Spec("dist_molefrac", 0.97, 0)])
    assert res.converged
    assert res.distillate.vf == 1.0
    assert np.isclose(res.P[-1], 120.0 + 0.7 * 14)
    assert np.all(np.diff(res.T) > 0)            # temperature rises down the column
    assert _balances(res)[1] < 1e-6


def test_vapour_and_subcooled_feeds(bt):
    for fd in (Stream.from_PVF("F", bt, 100.0, [0.4, 0.6], P_ATM, 0.6),
               Stream.from_TP("F", bt, 100.0, [0.4, 0.6], 320.0, P_ATM)):
        res = simulate(bt, fd, ColumnConfig(20, 10),
                       [Spec("reflux_ratio", 2.5), Spec("distillate_rate", 40.0)])
        assert res.converged and res.mesh_residual < 1e-8
        assert _balances(res)[1] < 1e-6


def test_infeasible_purity_flags_warning(bt, feed):
    res = simulate(bt, feed, ColumnConfig(5, 3),
                   [Spec("dist_molefrac", 0.9999, 0), Spec("bott_molefrac", 0.0001, 0)])
    assert not res.converged
    assert any("could not be met" in m for m in res.messages)


@pytest.mark.parametrize("specs", [
    [Spec("distillate_rate", 50.0), Spec("bottoms_rate", 50.0)],
    [Spec("reflux_ratio", 2.0)],
    [Spec("reflux_ratio", 2.0), Spec("distillate_rate", 150.0)],
    [Spec("reflux_ratio", 2.0), Spec("dist_molefrac", 1.5, 0)],
])
def test_bad_specs_rejected(bt, feed, specs):
    with pytest.raises(ColumnError):
        simulate(bt, feed, ColumnConfig(10, 5), specs)


def test_bad_config_rejected(bt, feed):
    with pytest.raises(ColumnError):
        simulate(bt, feed, ColumnConfig(10, 11), [Spec("reflux_ratio", 2), Spec("distillate_rate", 50)])


# -------------------------------------------------------------------- case
def test_case_roundtrip(tmp_path):
    c = Case()
    c.components = ["n-Hexane", "n-Heptane"]
    c.feed.z = [0.3, 0.7]
    c.column.condenser = "partial"
    c.specs = [Spec("dist_molefrac", 0.9, 0), Spec("reflux_ratio", 3.0)]
    p = tmp_path / "x.clab"
    c.save(p)
    c2 = Case.load(p)
    assert c2.to_dict() == c.to_dict()
    res = simulate(c2.thermo(), c2.feed_stream(), c2.column, c2.specs)
    assert res.converged


def test_case_rejects_bad_composition():
    c = Case()
    c.feed.z = [0.5, 0.6]
    with pytest.raises(ValueError):
        c.feed_stream()
