"""Liquid transport and volumetric properties for column sizing.

Sources (coefficients transcribed from the tables as distributed with the open-source
`chemicals` package, then checked against independent handbook values in
tests/test_properties.py):

  density          Perry's Chemical Engineers' Handbook, 8th ed., Table 2-32 (DIPPR
                   eq. 105)  rho = C1 / C2^(1 + (1 - T/C3)^C4)   [mol/m^3]
                   Water (eq. 119 in Perry's 8th ed., not eq. 105): VDI Heat Atlas,
                   PPDS saturated-liquid density fit.
  viscosity        Perry's 8th ed., Table 2-313 (DIPPR eq. 101)
                   mu = exp(C1 + C2/T + C3 ln T + C4 T^C5)       [Pa s]
  surface tension  Mulero & Cachadina, J. Phys. Chem. Ref. Data 41, 043105 (2012)
                   sigma = sum_i s_i (1 - T/Tc)^n_i              [N/m]
                   Ethylbenzene (not in Mulero): Jasper, J. Phys. Chem. Ref. Data 1,
                   841 (1972)  sigma = a - b t   [mN/m, t in degC]

Perry's 8th edition does not tabulate surface tension; it enters tray sizing only as
(sigma/20)^0.2, so a 10 % error changes the diameter by about 1 %.
Mixing rules: ideal volume additivity (density), ln mu = sum x ln mu_i (viscosity),
mole-fraction average (surface tension; overestimates aqueous-organic mixtures).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import components as complib

R_GAS = 8.314462618   # J/(mol K)


@dataclass(frozen=True)
class LiquidData:
    dens: tuple                 # Perry eq. 105 (C1 mol/m3, C2, C3 K, C4), or "water"
    visc: tuple                 # Perry eq. 101 (C1..C5), Pa s
    sigma: tuple                # Mulero (s0, n0, s1, n1, s2, n2, Tc) or ("jasper", a, b)
    t_range: tuple              # K, validity of the viscosity correlation (Perry)


_DATA = {
    "n-Butane": LiquidData((1067.7, 0.27188, 425.12, 0.28688),
                           (-7.2471, 534.82, -0.57469, -4.6625e-27, 10),
                           (0.05138, 1.209, 0, 0, 0, 0, 425.125), (134.86, 420.0)),
    "n-Pentane": LiquidData((849.47, 0.26726, 469.7, 0.27789),
                            (-53.509, 1836.6, 7.1409, -1.9627e-05, 2),
                            (0.08015, 1.408, 0.004384, 1.031, -0.03437, 1.818, 469.7),
                            (143.42, 465.15)),
    "n-Hexane": LiquidData((708.24, 0.26411, 507.6, 0.27537),
                           (-6.3276, 640.0, -0.694, 5.6884e21, -10),
                           (0.210952, 1.0962, -0.158485, 1.05893, 0, 0, 507.82),
                           (174.65, 406.08)),
    "n-Heptane": LiquidData((612.59, 0.26211, 540.2, 0.28141),
                            (-9.4622, 877.07, -0.23445, 1.4022e22, -10),
                            (0.07765, 1.319, -0.02599, 1.6, 0, 0, 540.13), (180.15, 432.16)),
    "n-Octane": LiquidData((526.6, 0.25693, 568.7, 0.28571),
                           (-7.556, 881.09, -0.52502, 4.6342e22, -10),
                           (0.34338, 1.6607, -0.50634, 1.9632, 0.2238, 2.3547, 569.32),
                           (211.15, 454.96)),
    "Cyclohexane": LiquidData((889.98, 0.27376, 553.8, 0.28571),
                              (-33.763, 2497.2, 3.2236, 0, 0),
                              (0.06485, 1.263, 0, 0, 0, 0, 553.64), (279.69, 443.04)),
    "Benzene": LiquidData((1025.9, 0.26666, 562.05, 0.28394),
                          (7.5117, 294.68, -2.794, 0, 0),
                          (0.07298, 1.232, -0.0007802, 0.8635, -0.0001756, 0.3065, 562.02),
                          (278.68, 545.0)),
    "Toluene": LiquidData((879.2, 0.27136, 591.75, 0.29241),
                          (-226.08, 6805.7, 37.542, -0.060853, 1),
                          (0.06897, 1.291, 0, 0, 0, 0, 591.75), (178.18, 383.78)),
    "Ethylbenzene": LiquidData((700.41, 0.26162, 617.15, 0.28454),
                               (-13.563, 1208.6, 0.377, 0, 0),
                               ("jasper", 31.48, 0.1094), (178.2, 413.1)),
    "p-Xylene": LiquidData((677.52, 0.25887, 616.2, 0.27596),
                           (-7.381, 911.7, -0.54152, 0, 0),
                           (0.0619, 1.21, 0, 0, 0, 0, 616.168), (286.41, 413.1)),
    "Acetone": LiquidData((1233.2, 0.25886, 508.2, 0.2913),
                          (-14.918, 1023.4, 0.5961, 0, 0),
                          (0.0633, 1.16, 0, 0, 0, 0, 508.1), (190.0, 329.44)),
    "Methanol": LiquidData((2326.7, 0.27073, 512.5, 0.24713),
                           (-25.317, 1789.2, 2.069, 0, 0),
                           (0.22421, 1.3355, -0.21408, 1.677, 0.083233, 4.4402, 513.38),
                           (175.47, 337.85)),
    "Ethanol": LiquidData((1628.8, 0.27469, 514.0, 0.23178),
                          (7.875, 781.98, -3.0418, 0, 0),
                          (0.05, 0.952, 0, 0, 0, 0, 513.9), (200.0, 440.0)),
    "Water": LiquidData("water",
                        (-52.843, 3703.6, 5.866, -5.879e-29, 10),
                        (-0.1306, 2.471, 0.2151, 1.233, 0, 0, 647.096), (273.16, 646.15)),
}

# VDI Heat Atlas (PPDS) saturated-liquid density of water, kg/m3:
# rho = rho_c + A tau^0.35 + B tau^(2/3) + C tau + D tau^(4/3),  tau = 1 - T/Tc
_WATER_PPDS = (647.1, 322.0, 1094.0233, -1813.2295, 3863.9557, -2479.813)


def has_data(name: str) -> bool:
    return name in _DATA


def data(name: str) -> LiquidData:
    try:
        return _DATA[name]
    except KeyError as exc:
        raise KeyError(f"No liquid property data for '{name}'") from exc


# ------------------------------------------------------------- pure liquids
def density(name: str, T: float) -> float:
    """Saturated-liquid density, kg/m3."""
    d = data(name).dens
    if d == "water":
        tc, rc, a, b, c, dd = _WATER_PPDS
        tau = max(1.0 - T / tc, 0.0)
        return rc + a * tau ** 0.35 + b * tau ** (2 / 3) + c * tau + dd * tau ** (4 / 3)
    c1, c2, c3, c4 = d
    tau = max(1.0 - T / c3, 0.0)
    return c1 / c2 ** (1.0 + tau ** c4) * complib.get(name).mw / 1000.0


def viscosity(name: str, T: float) -> float:
    """Liquid viscosity, Pa s."""
    c1, c2, c3, c4, c5 = data(name).visc
    return math.exp(c1 + c2 / T + c3 * math.log(T) + (c4 * T ** c5 if c4 else 0.0))


def surface_tension(name: str, T: float) -> float:
    """Surface tension against own vapour, N/m."""
    s = data(name).sigma
    if s[0] == "jasper":
        return max(s[1] - s[2] * (T - 273.15), 0.0) / 1000.0
    s0, n0, s1, n1, s2, n2, tc = s
    tau = max(1.0 - T / tc, 0.0)
    return s0 * tau ** n0 + s1 * tau ** n1 + s2 * tau ** n2


def in_range(name: str, T: float) -> bool:
    lo, hi = data(name).t_range
    return lo <= T <= hi


# ------------------------------------------------------------------ mixtures
def mix_density(names, x, T) -> float:
    """Liquid mixture density, kg/m3 (ideal volume additivity)."""
    mw = np.array([complib.get(n).mw for n in names])
    w = np.asarray(x) * mw
    w = w / w.sum()
    return 1.0 / float(sum(wi / density(n, T) for n, wi in zip(names, w)))


def mix_viscosity(names, x, T) -> float:
    """Liquid mixture viscosity, Pa s (ln mu = sum x_i ln mu_i)."""
    return math.exp(sum(xi * math.log(viscosity(n, T)) for n, xi in zip(names, x)))


def mix_surface_tension(names, x, T) -> float:
    """Liquid mixture surface tension, N/m (mole-fraction average)."""
    return float(sum(xi * surface_tension(n, T) for n, xi in zip(names, x)))


def vapour_density(names, y, T, P) -> float:
    """Ideal-gas vapour density, kg/m3 (P in kPa)."""
    mw = sum(yi * complib.get(n).mw for n, yi in zip(names, y))
    return P * 1000.0 * mw / 1000.0 / (R_GAS * T)
