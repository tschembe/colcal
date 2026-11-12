"""Liquid properties for sizing, checked against independent handbook values.

Correlation coefficients come from Perry's 8th ed. (density, viscosity) and Mulero &
Cachadina 2012 (surface tension). The reference points below are independent:
CRC Handbook of Chemistry and Physics (density at 20 degC, viscosity at 25 degC) and
Jasper 1972 / CRC (surface tension at 20 degC); water from IAPWS.
"""
import pytest

from cheminglab.core import components as complib
from cheminglab.core import liquid_props as lp

RHO_20C = {  # kg/m3
    "n-Butane": 579.0, "n-Pentane": 626.2, "n-Hexane": 659.4, "n-Heptane": 683.8,
    "n-Octane": 702.5, "Cyclohexane": 778.5, "Benzene": 876.5, "Toluene": 866.9,
    "Ethylbenzene": 866.5, "p-Xylene": 861.0, "Acetone": 790.0, "Methanol": 791.4,
    "Ethanol": 789.3, "Water": 998.2}
MU_25C = {  # mPa s
    "n-Pentane": 0.224, "n-Hexane": 0.300, "n-Heptane": 0.387, "n-Octane": 0.508,
    "Cyclohexane": 0.894, "Benzene": 0.604, "Toluene": 0.560, "Ethylbenzene": 0.631,
    "p-Xylene": 0.603, "Acetone": 0.306, "Methanol": 0.544, "Ethanol": 1.074,
    "Water": 0.890}
SIGMA_20C = {  # mN/m
    "n-Butane": 12.46, "n-Pentane": 16.05, "n-Hexane": 18.43, "n-Heptane": 20.14,
    "n-Octane": 21.62, "Cyclohexane": 24.95, "Benzene": 28.88, "Toluene": 28.52,
    "Ethylbenzene": 29.20, "p-Xylene": 28.31, "Acetone": 23.7, "Methanol": 22.51,
    "Ethanol": 22.39, "Water": 72.75}


def test_every_component_has_sizing_data():
    assert set(complib.names()) == set(RHO_20C) == set(SIGMA_20C)
    assert all(lp.has_data(n) for n in complib.names())


@pytest.mark.parametrize("name", sorted(RHO_20C))
def test_liquid_density_20C(name):
    assert lp.density(name, 293.15) == pytest.approx(RHO_20C[name], rel=0.01)


@pytest.mark.parametrize("name", sorted(MU_25C))
def test_liquid_viscosity_25C(name):
    # Perry's water fit reads 2.5 % above the IAPWS value at 25 degC
    assert lp.viscosity(name, 298.15) * 1e3 == pytest.approx(MU_25C[name], rel=0.03)


def test_butane_viscosity_near_0C():
    # saturated liquid n-butane, about 0.20 mPa s at 0 degC (NIST WebBook, approx.)
    assert lp.viscosity("n-Butane", 273.15) * 1e3 == pytest.approx(0.20, rel=0.08)


@pytest.mark.parametrize("name", sorted(SIGMA_20C))
def test_surface_tension_20C(name):
    assert lp.surface_tension(name, 293.15) * 1e3 == pytest.approx(SIGMA_20C[name], rel=0.02)


def test_water_at_100C():
    """IAPWS: rho 958.35 kg/m3, sigma 58.91 mN/m, mu 0.2818 mPa s."""
    assert lp.density("Water", 373.15) == pytest.approx(958.35, rel=0.003)
    assert lp.surface_tension("Water", 373.15) * 1e3 == pytest.approx(58.91, rel=0.005)
    assert lp.viscosity("Water", 373.15) * 1e3 == pytest.approx(0.2818, rel=0.05)


def test_temperature_trends():
    for n in complib.names():
        assert lp.density(n, 350.0) < lp.density(n, 300.0)
        assert lp.viscosity(n, 350.0) < lp.viscosity(n, 300.0)
        assert lp.surface_tension(n, 350.0) < lp.surface_tension(n, 300.0)


def test_mixing_rules():
    names = ["Benzene", "Toluene"]
    for x in ([1.0, 0.0], [0.0, 1.0]):
        n = names[0] if x[0] else names[1]
        assert lp.mix_density(names, x, 300.0) == pytest.approx(lp.density(n, 300.0))
        assert lp.mix_viscosity(names, x, 300.0) == pytest.approx(lp.viscosity(n, 300.0))
    rho = lp.mix_density(names, [0.5, 0.5], 300.0)
    assert lp.density("Toluene", 300.0) < rho < lp.density("Benzene", 300.0)
    # ideal gas: benzene vapour at its normal boiling point, 2.69 kg/m3
    assert lp.vapour_density(["Benzene"], [1.0], 353.24, 101.325) == pytest.approx(2.695,
                                                                                   rel=0.002)
