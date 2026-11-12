"""Design mode: product targets in, stages / feed stage / reflux out."""
import numpy as np
import pytest

from cheminglab.case import Case
from cheminglab.core.stream import Stream
from cheminglab.unitops.column import ColumnConfig, ColumnError, Spec, simulate, solve_RD
from cheminglab.unitops.design import DesignTargets, design_column, min_reflux_binary
from cheminglab.unitops.shortcut import feed_q


def _balances(res):
    F, D, B = res.feed, res.distillate, res.bottoms
    mass = np.abs(F.flow * F.z - D.flow * D.z - B.flow * B.z).max() / F.flow
    energy = F.flow * F.h / 3600 + res.Qr - res.Qc - D.flow * D.h / 3600 - B.flow * B.h / 3600
    return mass, abs(energy) / res.Qr


@pytest.fixture(scope="module")
def bt():
    c = Case()
    th = c.thermo()
    return c, th, c.feed_stream(th)


@pytest.fixture(scope="module")
def ew():
    c = Case.load("examples/ethanol_water_nrtl.clab")
    th = c.thermo()
    return c, th, c.feed_stream(th)


# ------------------------------------------------------------ minimum reflux
def test_min_reflux_matches_underwood_binary_formula(bt):
    """Near-constant volatility: equals the classical binary Underwood result
    Rmin = [xD/xF - a (1 - xD)/(1 - xF)] / (a - 1) for a saturated-liquid feed."""
    c, th, _ = bt
    feed = Stream.from_PVF("F", th, 100.0, np.array([0.45, 0.55]), 101.325, 0.0)
    xd, xb = 0.95, 0.10
    T = th.bubble_T(feed.z, 101.325)[0]
    a = th.rel_volatility(T, feed.z, 1)[0]          # alpha at the feed (pinch point)
    r_uw = (xd / 0.45 - a * (1 - xd) / 0.55) / (a - 1)
    r = min_reflux_binary(th, feed, 0, xd, xb, 101.325)
    assert abs(r / r_uw - 1) < 0.01


def test_min_reflux_tangent_pinch_ethanol_water(ew):
    """Ethanol-water near the azeotrope: the rectifying line touches the curve above
    the feed (tangent pinch), so Rmin exceeds the feed-pinch value - and it bounds
    the rigorous reflux of a long column. (At xD = 0.80 the pinch is still at the feed.)"""
    c, th, feed = ew
    xd, xb = 0.85, 0.01
    P = c.column.p_top
    r = min_reflux_binary(th, feed, 0, xd, xb, P)
    x = np.array([feed.z[0], 1 - feed.z[0]])
    T = th.bubble_T(x, P)[0]
    yq = (th.K(T, P, x) * x)[0]
    q = feed_q(th, feed)
    assert abs(q - 1) < 1e-6
    r_feed_pinch = (xd - yq) / (yq - feed.z[0])
    assert r > 1.5 * r_feed_pinch                   # tangent pinch is active
    # a long rigorous column needs a little more than Rmin (no CMO), never less
    res = simulate(th, feed, ColumnConfig(n_stages=60, feed_stage=50, p_top=P),
                   [Spec("dist_molefrac", xd, 0), Spec("bott_molefrac", 1 - xb, 1)])
    assert res.converged
    assert r < res.R < 1.15 * r


# -------------------------------------------------------------------- design
def _check_design(d, th, feed, targets):
    """Targets met, balances closed, and no smaller column would do (mole-fraction
    distillate target)."""
    assert targets.top_kind == "dist_molefrac"
    col = d.column
    assert col.converged
    for spec, achieved in col.spec_report:
        assert abs(achieved - spec.value) < 1e-6
    m, e = _balances(col)
    assert m < 1e-9 and e < 1e-6
    assert col.R <= d.r_design * (1 + 1e-9)          # rounding N up lowers R
    assert col.config.n_stages == d.n_stages and col.config.feed_stage == d.feed_stage
    # minimal: one stage fewer misses the targets at the design reflux, at any feed
    n = d.n_stages - 1
    for nf in range(2, n):
        s = solve_RD(th, feed, ColumnConfig(n_stages=n, feed_stage=nf,
                                            condenser=col.config.condenser,
                                            p_top=col.config.p_top), d.r_design, col.D)
        top = s["x"][0][d.lk] if col.config.condenser == "total" else s["y"][0][d.lk]
        assert not (s["converged"] and top >= targets.top_value - 1e-9), nf


def test_design_benzene_toluene(bt):
    c, th, feed = bt
    t = DesignTargets(top_value=0.95, bott_value=0.95, r_factor=1.3)
    d = design_column(th, feed, t)
    _check_design(d, th, feed, t)
    assert d.shortcut is not None
    assert abs(d.n_stages - d.shortcut.n_stages_column) <= 2   # ideal: FUG is good
    assert abs(d.r_min / d.shortcut.r_min - 1) < 0.05
    assert d.column.D == pytest.approx(50.0)


def test_design_partial_condenser_and_recovery_targets(bt):
    c, th, feed = bt
    t = DesignTargets(top_kind="dist_recovery", top_value=0.98,
                      bott_kind="bott_recovery", bott_value=0.97, r_factor=1.2)
    d = design_column(th, feed, t, condenser="partial", dp_stage=0.5)
    col = d.column
    assert col.converged and col.config.condenser == "partial"
    for spec, achieved in col.spec_report:
        assert abs(achieved - spec.value) < 1e-6
    m, e = _balances(col)
    assert m < 1e-9 and e < 1e-6
    assert col.P[-1] == pytest.approx(101.325 + 0.5 * (d.n_stages - 1))


def test_design_ethanol_water_corrects_shortcut(ew):
    """Non-ideal: Underwood overestimates Rmin and the shortcut misplaces the feed;
    the rigorous design still meets the targets."""
    c, th, feed = ew
    t = DesignTargets(top_value=0.80, bott_value=0.99, r_factor=1.3)
    d = design_column(th, feed, t, p_top=c.column.p_top)
    _check_design(d, th, feed, t)
    assert d.shortcut.r_min > 2 * d.r_min
    assert d.n_stages > d.shortcut.n_stages_column
    assert d.feed_stage > d.n_stages // 2           # dilute feed enters low


def test_design_rejects_azeotrope_crossing(ew):
    c, th, feed = ew
    with pytest.raises(ColumnError, match="azeotrope"):
        design_column(th, feed, DesignTargets(top_value=0.95, bott_value=0.99),
                      p_top=c.column.p_top)


@pytest.mark.parametrize("t", [
    DesignTargets(r_factor=1.0),
    DesignTargets(top_value=1.0),
    DesignTargets(bott_value=None),
    DesignTargets(top_kind="bott_molefrac"),
    DesignTargets(top_value=0.4),                  # distillate leaner than the feed
])
def test_design_rejects_bad_targets(bt, t):
    c, th, feed = bt
    with pytest.raises(ColumnError):
        design_column(th, feed, t)


def test_simulate_two_purity_specs_on_long_column(bt):
    """Regression: two composition specs fix D by mass balance; the search is on R
    only. The former 2-D search stalled at R = 1 on long columns."""
    c, th, feed = bt
    res = simulate(th, feed, ColumnConfig(n_stages=30, feed_stage=15),
                   [Spec("dist_molefrac", 0.95, 0), Spec("bott_molefrac", 0.95, 1)])
    assert res.converged
    assert [round(v, 9) for _, v in res.spec_report] == [0.95, 0.95]
    assert 1.1 < res.R < 1.3


# ---------------------------------------------------------------------- case
def test_case_design_targets_roundtrip_and_old_files(tmp_path):
    c = Case()
    c.design = DesignTargets(top_kind="dist_recovery", top_value=0.9, r_factor=1.5)
    p = tmp_path / "d.clab"
    c.save(str(p))
    assert Case.load(str(p)).design == c.design
    old = Case.load("examples/benzene_toluene.clab")       # written before design
    assert old.design == DesignTargets()


def test_design_inputs_do_not_need_specifications():
    c = Case.blank()
    assert "Specifications" in {page for page, _ in c.missing()}
    pages = {page for page, _ in c.missing_for_design()}
    assert "Specifications" not in pages and "Feed" in pages
    c.design.top_value = None
    assert ("Design", "distillate target") in c.missing_for_design()
