"""Condenser / reboiler sizing."""
import math

import pytest

from cheminglab.case import Case
from cheminglab.unitops.column import simulate
from cheminglab.unitops.exchangers import (
    CP_WATER, CondenserUtility, ExchangerError, ReboilerUtility, lmtd, size_condenser,
    size_from_result, size_reboiler, steam_latent, steam_tsat,
)


@pytest.mark.parametrize("P, t_c, latent", [      # saturated steam tables
    (101.325, 100.0, 2257.0),
    (300.0, 133.5, 2163.0),
    (1000.0, 179.9, 2015.0),
])
def test_steam_properties(P, t_c, latent):
    T = steam_tsat(P)
    assert abs(T - 273.15 - t_c) < 0.5
    assert abs(steam_latent(T) - latent) / latent < 0.025


def test_lmtd():
    assert lmtd(20.0, 20.0) == 20.0
    assert math.isclose(lmtd(40.0, 10.0), 30.0 / math.log(4.0))


def test_condenser_hand_calculation():
    # Q = 1000 kW, process 80 -> 80 degC, water 30 -> 40 degC, U = 800 W/m2K
    s = size_condenser(1000.0, 353.15, 353.15, CondenserUtility(303.15, 313.15, 800.0))
    lm = (50.0 - 40.0) / math.log(50.0 / 40.0)
    assert math.isclose(s.lmtd, lm, rel_tol=1e-9)
    assert math.isclose(s.area, 1000e3 / (800.0 * lm), rel_tol=1e-9)
    assert math.isclose(s.cw_mass, 1000.0 / (CP_WATER * 10.0) * 3600.0, rel_tol=1e-9)
    assert not s.warnings
    # Q = U A LMTD closes
    assert math.isclose(800.0 * s.area * s.lmtd / 1000.0, 1000.0, rel_tol=1e-9)


def test_reboiler_hand_calculation():
    u = ReboilerUtility(300.0, 1000.0)
    s = size_reboiler(1000.0, 383.15, u)
    assert math.isclose(s.dT, steam_tsat(300.0) - 383.15)
    assert math.isclose(s.area, 1000e3 / (1000.0 * s.dT), rel_tol=1e-9)
    assert math.isclose(s.steam_mass * s.latent / 3600.0, 1000.0, rel_tol=1e-9)


def test_temperature_cross_and_cold_steam_flagged():
    c = size_condenser(500.0, 310.0, 309.0, CondenserUtility(303.15, 313.15, 800.0))
    assert c.area is None and "cross" in c.warnings[0]
    assert c.cw_mass is not None                      # water flow is still defined
    r = size_reboiler(500.0, 450.0, ReboilerUtility(300.0, 1000.0))
    assert r.area is None and "steam" in r.warnings[0].lower()


def test_driving_force_warnings():
    assert "below" in size_reboiler(500.0, steam_tsat(300.0) - 5.0,
                                    ReboilerUtility()).warnings[0]
    assert "film boiling" in size_reboiler(500.0, steam_tsat(300.0) - 80.0,
                                           ReboilerUtility()).warnings[0]
    c = size_condenser(500.0, 316.0, 315.0, CondenserUtility(303.15, 313.15, 800.0))
    assert "approach" in c.warnings[0]


@pytest.mark.parametrize("util", [
    CondenserUtility(313.15, 303.15, 800.0),          # outlet below inlet
    CondenserUtility(303.15, 313.15, 0.0),
    CondenserUtility(None, 313.15, 800.0),
])
def test_bad_condenser_input(util):
    with pytest.raises(ExchangerError):
        size_condenser(100.0, 350.0, 349.0, util)


def test_bad_steam_pressure():
    with pytest.raises(ExchangerError):
        size_reboiler(100.0, 350.0, ReboilerUtility(0.1, 1000.0))


def test_sizing_from_column_result():
    c = Case()
    th = c.thermo()
    res = simulate(th, c.feed_stream(th), c.column, c.specs)
    cond, reb = size_from_result(res, c.cond_util, c.reb_util)
    assert cond.Q == res.Qc and reb.Q == res.Qr
    assert cond.T_in >= cond.T_out                    # vapour cools into condensate
    assert cond.area > 0 and reb.area > 0 and reb.steam_mass > 0


def test_case_roundtrip_keeps_utilities(tmp_path):
    c = Case()
    c.cond_util.cw_in = 298.15
    c.reb_util.steam_P = 450.0
    p = tmp_path / "u.clab"
    c.save(p)
    c2 = Case.load(p)
    assert c2.cond_util.cw_in == 298.15 and c2.reb_util.steam_P == 450.0


def test_blank_case_reports_missing_inputs():
    c = Case.blank()
    pages = {page for page, _ in c.missing()}
    assert pages == {"Feed", "Column", "Specifications"}
    with pytest.raises(ValueError, match="Required input missing"):
        c.feed_stream()
    assert Case().missing() == []
