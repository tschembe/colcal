"""NRTL model and non-ideal column tests, checked against literature data."""
import numpy as np
import pytest

from cheminglab.case import Case
from cheminglab.core import nrtl_data
from cheminglab.core.stream import Stream
from cheminglab.core.thermo import IdealThermo, NRTLThermo, make_thermo
from cheminglab.unitops.column import ColumnConfig, ColumnError, Spec, simulate, solve_RD
from cheminglab.unitops.shortcut import ShortcutError, shortcut

P_ATM = 101.325


def nrtl(c1, c2):
    return make_thermo("nrtl", [c1, c2], nrtl_data.lookup(c1, c2))


# --------------------------------------------------------------- the model
def test_zero_parameters_equal_ideal():
    th0 = make_thermo("nrtl", ["Benzene", "Toluene"], nrtl_data.zero())
    thi = IdealThermo(["Benzene", "Toluene"])
    x = np.array([0.3, 0.7])
    assert np.allclose(th0.lngamma(360.0, x), 0.0)
    assert np.isclose(th0.bubble_T(x, P_ATM)[0], thi.bubble_T(x, P_ATM)[0])


def test_component_order_invariance():
    a = nrtl("Ethanol", "Water")
    b = nrtl("Water", "Ethanol")
    assert np.allclose(a.lngamma(350.0, np.array([0.3, 0.7])),
                       b.lngamma(350.0, np.array([0.7, 0.3]))[::-1])


def test_gibbs_duhem_consistency():
    # sum x_i d(ln gamma_i)/dx_1 = 0 at constant T
    th = nrtl("Ethanol", "Water")
    for x1 in (0.1, 0.4, 0.8):
        h = 1e-6
        lp = th.lngamma(350.0, np.array([x1 + h, 1 - x1 - h]))
        lm = th.lngamma(350.0, np.array([x1 - h, 1 - x1 + h]))
        d = (lp - lm) / (2 * h)
        assert abs(x1 * d[0] + (1 - x1) * d[1]) < 1e-6


def test_infinite_dilution_ethanol_water():
    th = nrtl("Ethanol", "Water")
    g1 = th.gamma(351.0, np.array([1e-9, 1 - 1e-9]))[0]
    g2 = th.gamma(351.0, np.array([1 - 1e-9, 1e-9]))[1]
    assert 4.0 < g1 < 7.5        # literature ~ 5-7
    assert 2.0 < g2 < 3.0        # literature ~ 2.5


# ---------------------------------------------------------------- VLE data
@pytest.mark.parametrize("pair, x_az, t_az, tol_x, tol_t", [
    (("Ethanol", "Water"), 0.894, 78.15, 0.01, 0.3),      # Perry / CRC
    (("Acetone", "Methanol"), 0.80, 55.5, 0.03, 0.5),
])
def test_azeotropes(pair, x_az, t_az, tol_x, tol_t):
    az = nrtl(*pair).azeotrope(P_ATM)
    assert az is not None
    assert abs(az[0] - x_az) < tol_x
    assert abs(az[1] - 273.15 - t_az) < tol_t


@pytest.mark.parametrize("pair", [("Methanol", "Water"), ("Acetone", "Water")])
def test_no_azeotrope(pair):
    assert nrtl(*pair).azeotrope(P_ATM) is None


@pytest.mark.parametrize("pair, x1, y1_lit, t_lit", [
    (("Methanol", "Water"), 0.10, 0.418, 87.7),            # Perry's VLE table
    (("Methanol", "Water"), 0.50, 0.779, 73.1),
    (("Ethanol", "Water"), 0.10, 0.437, 86.4),
    (("Ethanol", "Water"), 0.50, 0.656, 79.8),
])
def test_vle_points(pair, x1, y1_lit, t_lit):
    th = nrtl(*pair)
    x = np.array([x1, 1 - x1])
    T = th.bubble_T(x, P_ATM)[0]
    y = th.K(T, P_ATM, x) * x
    assert abs(y[0] - y1_lit) < 0.015
    assert abs(T - 273.15 - t_lit) < 0.6


def test_flash_material_balance_nonideal():
    th = nrtl("Ethanol", "Water")
    z = np.array([0.3, 0.7])
    T, x, y = th.flash_PVF(z, P_ATM, 0.4)
    assert np.allclose(0.4 * y + 0.6 * x, z, atol=1e-9)
    assert np.allclose(y, th.K(T, P_ATM, x) * x, atol=1e-9)


def test_excess_enthalpy_sign_ethanol_water():
    # ethanol-water mixing is exothermic near room temperature (h_E < 0)
    th = nrtl("Ethanol", "Water")
    assert th.hE(298.15, np.array([0.3, 0.7])) < 0


# ---------------------------------------------------------------- columns
@pytest.fixture
def ew():
    c = Case()
    c.components = ["Ethanol", "Water"]
    c.thermo_model = "nrtl"
    c.reset_nrtl()
    c.feed.z = [0.1, 0.9]
    th = c.thermo()
    return th, c.feed_stream(th)


def _energy_closure(r):
    F, D, B = r.feed, r.distillate, r.bottoms
    return abs(F.flow * F.h / 3600 + r.Qr - r.Qc - D.flow * D.h / 3600 - B.flow * B.h / 3600)


@pytest.mark.parametrize("R, D", [(5.0, 11.0), (5.0, 11.5), (2.0, 12.0), (1.0, 12.4)])
def test_pinched_columns_converge(ew, R, D):
    th, f = ew
    s = solve_RD(th, f, ColumnConfig(30, 20), R, D)
    assert s["converged"], s["method"]


def test_purity_specs_ethanol_water(ew):
    th, f = ew
    r = simulate(th, f, ColumnConfig(30, 20),
                 [Spec("dist_molefrac", 0.80, 0), Spec("bott_molefrac", 0.001, 0)])
    assert r.converged and r.mesh_residual < 1e-8
    assert abs(r.distillate.z[0] - 0.80) < 1e-6
    assert _energy_closure(r) < 1e-6
    assert r.distillate.z[0] < 0.8968        # stays on the feed side of the azeotrope


def test_tangent_pinch_needs_bracketing(ew):
    # x_D = 0.85 at R = 5 is reachable only past a flat (pinched) region in D
    th, f = ew
    r = simulate(th, f, ColumnConfig(30, 20),
                 [Spec("dist_molefrac", 0.85, 0), Spec("reflux_ratio", 5.0)])
    assert r.converged
    assert abs(r.distillate.z[0] - 0.85) < 1e-6


@pytest.mark.parametrize("specs, text", [
    ([Spec("dist_molefrac", 0.95, 0), Spec("reflux_ratio", 5.0)], "azeotrope"),
    ([Spec("dist_recovery", 0.99, 0), Spec("bott_recovery", 0.99, 1)], "azeotrope"),
    ([Spec("dist_recovery", 0.99, 0), Spec("bott_molefrac", 0.001, 0)], "mass balance"),
])
def test_infeasible_specs_rejected_immediately(ew, specs, text):
    th, f = ew
    with pytest.raises(ColumnError, match=text):
        simulate(th, f, ColumnConfig(30, 20), specs)


def test_acetone_methanol_limited_by_azeotrope():
    c = Case()
    c.components = ["Acetone", "Methanol"]
    c.thermo_model = "nrtl"
    c.reset_nrtl()
    th = c.thermo()
    r = simulate(th, c.feed_stream(th), ColumnConfig(40, 20),
                 [Spec("reflux_ratio", 5.0), Spec("distillate_rate", 50.0)])
    assert r.converged
    az = th.azeotrope(P_ATM)[0]
    assert r.distillate.z[0] < az


def test_shortcut_refuses_split_across_azeotrope(ew):
    th, f = ew
    with pytest.raises(ShortcutError, match="azeotrope"):
        shortcut(th, f, P_ATM, P_ATM, 0, 1, 0.995, 0.99, 1.3)


def test_infeasible_vapour_feed_reported():
    c = Case()
    c.components = ["Ethanol", "Water"]
    c.thermo_model = "nrtl"
    c.reset_nrtl()
    c.feed.z = [0.1, 0.9]
    c.feed.vf = 0.5
    th = c.thermo()
    r = simulate(th, c.feed_stream(th), ColumnConfig(25, 12, "partial"),
                 [Spec("reflux_ratio", 3.0), Spec("distillate_rate", 10.0)])
    assert not r.converged
    assert any("infeasible" in m for m in r.messages)


def test_case_roundtrip_keeps_nrtl(tmp_path):
    c = Case()
    c.components = ["Ethanol", "Water"]
    c.thermo_model = "nrtl"
    c.reset_nrtl()
    c.nrtl["alpha"] = 0.25
    p = tmp_path / "ew.clab"
    c.save(p)
    c2 = Case.load(p)
    assert c2.thermo_model == "nrtl" and c2.nrtl["alpha"] == 0.25
    assert isinstance(c2.thermo(), NRTLThermo)


def test_old_v1_file_loads_as_ideal(tmp_path):
    d = Case().to_dict()
    d.pop("nrtl")
    d["thermo"] = "ideal"
    d["version"] = 1
    import json
    p = tmp_path / "old.clab"
    p.write_text(json.dumps(d))
    c = Case.load(p)
    assert c.thermo_model == "ideal"
