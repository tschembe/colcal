"""Tray column sizing: overall efficiency, actual trays, diameter and height.

Works on any solved column (simulation or applied design). Method (Seader, Henley &
Roper, Separation Process Principles, ch. 6; Perry's 8th ed., sec. 14):

  Overall tray efficiency - O'Connell correlation (Lockett's fit):
      E_o = 0.492 (alpha mu_L)^-0.245
  alpha: light/heavy-key relative volatility, mu_L: feed liquid viscosity [cP], both at
  the average of top and bottom temperature. Actual trays = ceil(theoretical trays / E_o)
  with theoretical trays = N - 2 (condenser and reboiler are not trays).

  Diameter - Fair's flooding correlation, Lygeros & Magoulas fit (Hydrocarbon Process.
  65(12), 43, 1986):
      C_SB = 0.0105 + 0.1496 TS^0.755 exp(-1.463 F_LV^0.842)   [m/s, TS in m]
      F_LV = (L/V) (rho_V/rho_L)^0.5                           (mass flows)
      U_f  = C_SB (sigma/20)^0.2 ((rho_L - rho_V)/rho_V)^0.5   (sigma in mN/m)
      A_d/A_T = 0.1 (F_LV <= 0.1), 0.1 + (F_LV - 0.1)/9, 0.2 (F_LV >= 1)
      D = [4 G / (f U_f pi (1 - A_d/A_T) rho_V)]^0.5           (f = fraction of flood)
  evaluated on every tray; the section diameter is the largest on that section.

  Height: H = (N_actual - 1) TS + top space + bottom space.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..core import components as complib
from ..core import liquid_props as lp
from ..core.thermo import IdealThermo


class SizingError(ValueError):
    pass


@dataclass
class SizingInput:
    tray_spacing: float = 0.6        # m (24 in)
    flood_fraction: float = 0.8      # design vapour velocity / flooding velocity
    top_space: float = 1.2           # m above the top tray (vapour disengagement)
    bottom_space: float = 2.0        # m below the bottom tray (liquid sump)
    efficiency: float | None = None  # overall tray efficiency; None = O'Connell


@dataclass
class TrayLoad:
    stage: int              # column numbering (1 = condenser)
    vapour: float           # kg/s
    liquid: float           # kg/s
    rho_v: float            # kg/m3
    rho_l: float            # kg/m3
    sigma: float            # N/m
    f_lv: float
    c_sb: float             # m/s
    u_flood: float          # m/s
    ad_frac: float
    diameter: float         # m


@dataclass
class ColumnSizing:
    efficiency: float               # used
    efficiency_oconnell: float
    alpha: float                    # key relative volatility at the average temperature
    mu_feed: float                  # Pa s, feed liquid at the average temperature
    n_trays_theoretical: int
    n_trays_actual: int
    d_rect: float                   # m, largest required above the feed
    d_strip: float                  # m, largest required from the feed tray down
    diameter: float                 # m, required (largest)
    diameter_selected: float        # m, rounded up to 0.1 m
    height: float                   # m
    trays: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


def c_sb_flood(f_lv: float, tray_spacing: float) -> float:
    """Fair's flooding capacity parameter C_SB [m/s] (Lygeros-Magoulas fit)."""
    f = max(f_lv, 0.01)
    return 0.0105 + 0.1496 * tray_spacing ** 0.755 * math.exp(-1.463 * f ** 0.842)


def downcomer_fraction(f_lv: float) -> float:
    if f_lv <= 0.1:
        return 0.1
    if f_lv >= 1.0:
        return 0.2
    return 0.1 + (f_lv - 0.1) / 9.0


def oconnell(alpha: float, mu_cp: float) -> float:
    """Overall tray efficiency (O'Connell, Lockett fit), alpha * mu in cP."""
    return 0.492 * (alpha * mu_cp) ** -0.245


def _validate(inp: SizingInput):
    if inp.tray_spacing is None or not 0.15 <= inp.tray_spacing <= 1.0:
        raise SizingError("Tray spacing must be between 0.15 and 1.0 m.")
    if inp.flood_fraction is None or not 0.3 <= inp.flood_fraction <= 0.95:
        raise SizingError("Fraction of flooding must be between 0.3 and 0.95.")
    for v, what in ((inp.top_space, "Top space"), (inp.bottom_space, "Bottom space")):
        if v is None or v < 0:
            raise SizingError(f"{what} must be zero or positive.")
    if inp.efficiency is not None and not 0.05 <= inp.efficiency <= 1.0:
        raise SizingError("Tray efficiency must be between 0.05 and 1.")


def size_column(result, thermo: IdealThermo, inp: SizingInput) -> ColumnSizing:
    """Size the tray column for a solved ColumnResult."""
    _validate(inp)
    names = thermo.names
    missing = [n for n in names if not lp.has_data(n)]
    if missing:
        raise SizingError("No liquid property data for " + ", ".join(missing) + ".")
    cfg = result.config
    N = cfg.n_stages
    if N < 3:
        raise SizingError("The column has no trays.")
    warnings = []
    mw = np.array([complib.get(n).mw for n in names])
    fs = cfg.feed_stage - 1                  # 0-based feed stage

    # ---- tray hydraulics, trays are stages 2..N-1 (0-based 1..N-2)
    trays = []
    out_of_range = set()
    for j in range(1, N - 1):
        T, P = float(result.T[j]), float(result.P[j])
        x, y = result.x[j], result.y[j]
        G = result.V[j] * float(y @ mw) / 3600.0          # kg/s vapour leaving tray
        Lm = result.L[j] * float(x @ mw) / 3600.0         # kg/s liquid leaving tray
        if G <= 0 or Lm <= 0:
            raise SizingError(f"No vapour or liquid flow on stage {j + 1}.")
        rho_v = lp.vapour_density(names, y, T, P)
        rho_l = lp.mix_density(names, x, T)
        sigma = lp.mix_surface_tension(names, x, T)
        f_lv = Lm / G * math.sqrt(rho_v / rho_l)
        c_sb = c_sb_flood(f_lv, inp.tray_spacing)
        u_f = c_sb * (sigma * 1000.0 / 20.0) ** 0.2 * math.sqrt((rho_l - rho_v) / rho_v)
        ad = downcomer_fraction(f_lv)
        d = math.sqrt(4.0 * G / (inp.flood_fraction * u_f * math.pi * (1.0 - ad) * rho_v))
        trays.append(TrayLoad(j + 1, G, Lm, rho_v, rho_l, sigma, f_lv, c_sb, u_f, ad, d))
        out_of_range |= {n for n in names if not lp.in_range(n, T)}
        if f_lv > 2.0:
            warnings.append(f"Stage {j + 1}: flow parameter {f_lv:.2f} is beyond Fair's "
                            "chart; the diameter is an extrapolation.")
    rect = [t.diameter for t in trays if t.stage - 1 < fs]
    strip = [t.diameter for t in trays if t.stage - 1 >= fs]
    d_rect = max(rect) if rect else 0.0
    d_strip = max(strip) if strip else 0.0
    d_req = max(d_rect, d_strip)

    # ---- efficiency and actual trays
    T_avg = 0.5 * (float(result.T[0]) + float(result.T[-1]))
    z = result.feed.z
    lk = int(np.argmin(thermo.tb))
    hk = int(np.argmax(thermo.tb))
    alpha = float(thermo.rel_volatility(T_avg, z, hk)[lk])
    mu = lp.mix_viscosity(names, z, T_avg)
    am = alpha * mu * 1000.0
    e_oc = min(max(oconnell(alpha, mu * 1000.0), 0.1), 1.0)
    if not 0.1 <= am <= 7.5:
        warnings.append(f"alpha * mu = {am:.3g} cP is outside the O'Connell data range "
                        "(0.1 - 7.5); the efficiency is extrapolated.")
    if thermo.nc == 2 and hasattr(thermo, "scaled"):
        warnings.append("O'Connell uses one average relative volatility; for strongly "
                        "non-ideal mixtures enter a tray efficiency if one is known.")
    eff = inp.efficiency if inp.efficiency is not None else e_oc
    n_th = N - 2
    n_act = max(int(math.ceil(n_th / eff - 1e-9)), 1)
    height = (n_act - 1) * inp.tray_spacing + inp.top_space + inp.bottom_space

    d_sel = math.ceil(d_req / 0.1 - 1e-9) * 0.1
    if d_req < 0.6:
        warnings.append(f"Diameter {d_req:.2f} m: below about 0.6 m a packed column is "
                        "usually preferred to trays.")
    if d_req > 6.0:
        warnings.append(f"Diameter {d_req:.1f} m is very large; consider several columns "
                        "or multi-pass trays.")
    if height / max(d_sel, 1e-9) > 30:
        warnings.append(f"Height/diameter = {height / d_sel:.0f}: a slender column "
                        "(above about 30) needs mechanical review.")
    if out_of_range:
        warnings.append("Property correlations used outside their temperature range for "
                        + ", ".join(sorted(out_of_range)) + ".")
    return ColumnSizing(eff, e_oc, alpha, mu, n_th, n_act, d_rect, d_strip, d_req, d_sel,
                        height, trays, warnings)
