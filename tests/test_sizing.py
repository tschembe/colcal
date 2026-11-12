"""Tray column sizing: efficiency, flooding diameter, height."""
import copy
import math

import numpy as np
import pytest

from cheminglab.case import Case
from cheminglab.core import liquid_props as lp
from cheminglab.unitops.column import simulate
from cheminglab.unitops.sizing import (SizingError, SizingInput, c_sb_flood,
                                       downcomer_fraction, oconnell, size_column)


@pytest.fixture(scope="module")
def bt():
    c = Case()
    th = c.thermo()
    feed = c.feed_stream(th)
    return c, th, feed, simulate(th, feed, c.column, c.specs)


# ------------------------------------------------------------- correlations
@pytest.mark.parametrize("f_lv, chart", [(0.01, 0.38), (0.1, 0.30), (1.0, 0.12)])
def test_fair_flooding_capacity_24in(f_lv, chart):
    """Lygeros-Magoulas fit vs. Fair's chart, 24 in (0.61 m) spacing, C_SB in ft/s
    (chart readings, about +-10 %)."""
    assert c_sb_flood(f_lv, 0.6096) / 0.3048 == pytest.approx(chart, rel=0.12)


def test_flooding_capacity_trends():
    assert c_sb_flood(0.05, 0.9) > c_sb_flood(0.05, 0.6) > c_sb_flood(0.05, 0.3)
    assert c_sb_flood(0.01, 0.6) > c_sb_flood(0.1, 0.6) > c_sb_flood(1.0, 0.6)
    assert c_sb_flood(0.001, 0.6) == c_sb_flood(0.01, 0.6)       # chart starts at 0.01


def test_downcomer_fraction():
    assert downcomer_fraction(0.05) == 0.1 and downcomer_fraction(2.0) == 0.2
    assert downcomer_fraction(0.55) == pytest.approx(0.15)


def test_oconnell_chart_points():
    """O'Connell (Lockett fit): about 49 % at alpha*mu = 1 cP, 73 % at 0.2, 28 % at 10."""
    assert oconnell(1.0, 1.0) == pytest.approx(0.492)
    assert oconnell(1.0, 0.2) == pytest.approx(0.73, abs=0.01)
    assert oconnell(2.0, 5.0) == pytest.approx(0.28, abs=0.01)


# ------------------------------------------------------------------ sizing
def test_benzene_toluene_column(bt):
    c, th, feed, res = bt
    s = size_column(res, th, SizingInput())
    # typical benzene/toluene tray efficiency 50-60 %
    assert 0.5 < s.efficiency == s.efficiency_oconnell < 0.6
    assert s.n_trays_theoretical == c.column.n_stages - 2
    assert s.n_trays_actual == math.ceil(s.n_trays_theoretical / s.efficiency)
    assert 0.9 < s.diameter < 1.5                 # 100 kmol/h at 1 atm
    assert s.diameter == max(s.d_rect, s.d_strip)
    assert s.diameter_selected == pytest.approx(math.ceil(s.diameter * 10) / 10)
    assert s.height == pytest.approx((s.n_trays_actual - 1) * 0.6 + 1.2 + 2.0)
    assert len(s.trays) == c.column.n_stages - 2 and not s.warnings


def test_top_tray_hand_calculation(bt):
    """Recompute the stage-2 diameter directly from the column profile."""
    c, th, feed, res = bt
    s = size_column(res, th, SizingInput())
    j, names = 1, th.names
    mw = np.array([lp.complib.get(n).mw for n in names])
    G = res.V[j] * (res.y[j] @ mw) / 3600
    L = res.L[j] * (res.x[j] @ mw) / 3600
    rv = res.P[j] * 1e3 * (res.y[j] @ mw) / 1e3 / (8.314462618 * res.T[j])
    rl = 1 / sum(w / lp.density(n, res.T[j])
                 for n, w in zip(names, res.x[j] * mw / (res.x[j] @ mw)))
    sig = sum(x * lp.surface_tension(n, res.T[j]) for n, x in zip(names, res.x[j]))
    flv = L / G * math.sqrt(rv / rl)
    uf = c_sb_flood(flv, 0.6) * (sig * 1e3 / 20) ** 0.2 * math.sqrt((rl - rv) / rv)
    d = math.sqrt(4 * G / (0.8 * uf * math.pi * (1 - downcomer_fraction(flv)) * rv))
    assert s.trays[0].stage == 2
    assert s.trays[0].diameter == pytest.approx(d, rel=1e-12)


def test_diameter_scales_with_square_root_of_throughput(bt):
    c, th, feed, res = bt
    c2 = copy.deepcopy(c)
    c2.feed.flow *= 4.0
    c2.specs[1].value *= 4.0                       # distillate rate
    f2 = c2.feed_stream(th)
    r2 = simulate(th, f2, c2.column, c2.specs)
    d1 = size_column(res, th, SizingInput()).diameter
    d2 = size_column(r2, th, SizingInput()).diameter
    assert d2 / d1 == pytest.approx(2.0, rel=1e-6)


def test_user_efficiency_and_inputs(bt):
    c, th, feed, res = bt
    s = size_column(res, th, SizingInput(efficiency=0.75, tray_spacing=0.45,
                                         top_space=1.0, bottom_space=1.5))
    assert s.n_trays_actual == math.ceil(18 / 0.75)
    assert s.height == pytest.approx((s.n_trays_actual - 1) * 0.45 + 2.5)
    # closer tray spacing -> lower flooding velocity -> wider column
    assert s.diameter > size_column(res, th, SizingInput()).diameter


@pytest.mark.parametrize("inp", [
    SizingInput(tray_spacing=0.05), SizingInput(flood_fraction=1.0),
    SizingInput(top_space=-1), SizingInput(efficiency=1.5), SizingInput(tray_spacing=None)])
def test_bad_inputs_rejected(bt, inp):
    c, th, feed, res = bt
    with pytest.raises(SizingError):
        size_column(res, th, inp)


def test_small_nonideal_column_warns():
    c = Case.load("examples/ethanol_water_nrtl.clab")
    th = c.thermo()
    feed = c.feed_stream(th)
    res = simulate(th, feed, c.column, c.specs)
    s = size_column(res, th, SizingInput())
    assert any("packed" in w for w in s.warnings)
    assert any("non-ideal" in w for w in s.warnings)


def test_case_sizing_roundtrip(tmp_path):
    c = Case()
    c.sizing = SizingInput(tray_spacing=0.5, efficiency=0.7)
    p = tmp_path / "s.clab"
    c.save(str(p))
    assert Case.load(str(p)).sizing == c.sizing
    assert Case.load("examples/benzene_toluene.clab").sizing == SizingInput()
