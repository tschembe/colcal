"""Condenser and reboiler sizing from a solved column:  Q = U * A * dT.

Condenser: cooling water, counter-current, log-mean temperature difference.
Reboiler: condensing saturated steam against the boiling bottoms (both sides
isothermal), dT = T_steam - T_bottoms.

Internal units: T [K], P [kPa], Q [kW], U [W/m2.K], A [m2], mass flow [kg/h],
volume flow [m3/h], latent heat [kJ/kg].
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

CP_WATER = 4.18          # kJ/(kg K), liquid water
RHO_WATER = 995.0        # kg/m3 near 30-40 degC
MW_WATER = 18.015
_TC_W, _TB_W, _DHB_W = 647.1, 373.15, 40650.0     # K, K, kJ/kmol
# Antoine for water, log10(P/mmHg) = A - B/(C + T/degC), two ranges
_ANT_LOW = (8.07131, 1730.63, 233.426)             # 1 - 100 degC
_ANT_HIGH = (8.14019, 1810.94, 244.485)            # 99 - 374 degC
MMHG_TO_KPA = 0.133322368

MIN_APPROACH = 5.0       # K, warn below this
REB_DT_LOW, REB_DT_HIGH = 10.0, 50.0   # K, recommended reboiler driving force


class ExchangerError(ValueError):
    pass


@dataclass
class CondenserUtility:
    cw_in: float = 303.15        # cooling water supply temperature, K
    cw_out: float = 313.15       # cooling water return temperature, K
    U: float = 800.0             # overall heat-transfer coefficient, W/m2.K


@dataclass
class ReboilerUtility:
    steam_P: float = 300.0       # saturated steam pressure, kPa (absolute)
    U: float = 1000.0            # overall heat-transfer coefficient, W/m2.K


@dataclass
class CondenserSizing:
    Q: float                     # kW
    T_in: float                  # process vapour in, K
    T_out: float                 # process out, K
    dT_hot: float = None         # T_in - cw_out
    dT_cold: float = None        # T_out - cw_in
    lmtd: float = None           # K
    area: float = None           # m2
    cw_mass: float = None        # kg/h
    cw_vol: float = None         # m3/h
    warnings: list = field(default_factory=list)


@dataclass
class ReboilerSizing:
    Q: float                     # kW
    T_proc: float                # boiling bottoms temperature, K
    T_steam: float = None        # K
    latent: float = None         # kJ/kg
    dT: float = None             # K
    area: float = None           # m2
    steam_mass: float = None     # kg/h
    warnings: list = field(default_factory=list)


# ------------------------------------------------------------------ steam
def steam_tsat(P: float) -> float:
    """Saturation temperature [K] of water at pressure P [kPa]."""
    if P is None or not 1.0 <= P <= 15000.0:
        raise ExchangerError("Steam pressure must be between 1 and 15000 kPa (absolute).")
    lp = math.log10(P / MMHG_TO_KPA)
    A, B, C = _ANT_LOW
    t = B / (A - lp) - C
    if t > 100.0:
        A, B, C = _ANT_HIGH
        t = B / (A - lp) - C
    return t + 273.15


def steam_latent(T: float) -> float:
    """Latent heat of condensation of steam [kJ/kg] at T [K] (Watson)."""
    tr = max((_TC_W - T) / (_TC_W - _TB_W), 0.0)
    return _DHB_W * tr ** 0.38 / MW_WATER


def lmtd(dt1: float, dt2: float) -> float:
    if abs(dt1 - dt2) < 1e-9:
        return dt1
    return (dt1 - dt2) / math.log(dt1 / dt2)


# ----------------------------------------------------------------- sizing
def size_condenser(Q: float, T_in: float, T_out: float, u: CondenserUtility) -> CondenserSizing:
    """Q [kW] removed; process side goes from T_in (vapour) to T_out (condensate)."""
    s = CondenserSizing(Q, T_in, T_out)
    if None in (u.cw_in, u.cw_out, u.U):
        raise ExchangerError("Enter cooling-water temperatures and U for the condenser.")
    if u.U <= 0:
        raise ExchangerError("Condenser U must be positive.")
    if u.cw_out <= u.cw_in:
        raise ExchangerError("Cooling-water outlet temperature must be above the inlet.")
    s.cw_mass = Q / (CP_WATER * (u.cw_out - u.cw_in)) * 3600.0
    s.cw_vol = s.cw_mass / RHO_WATER
    s.dT_hot = T_in - u.cw_out
    s.dT_cold = T_out - u.cw_in
    if min(s.dT_hot, s.dT_cold) <= 0.0:
        s.warnings.append("Temperature cross: the cooling water is not colder than the "
                          "process side everywhere. Lower the water temperatures or raise "
                          "the column pressure.")
        return s
    s.lmtd = lmtd(s.dT_hot, s.dT_cold)
    s.area = Q * 1000.0 / (u.U * s.lmtd)
    if min(s.dT_hot, s.dT_cold) < MIN_APPROACH:
        s.warnings.append(f"Minimum temperature approach is below {MIN_APPROACH:g} K: "
                          "large area.")
    return s


def size_reboiler(Q: float, T_proc: float, u: ReboilerUtility) -> ReboilerSizing:
    """Q [kW] supplied by condensing steam to bottoms boiling at T_proc."""
    s = ReboilerSizing(Q, T_proc)
    if None in (u.steam_P, u.U):
        raise ExchangerError("Enter the steam pressure and U for the reboiler.")
    if u.U <= 0:
        raise ExchangerError("Reboiler U must be positive.")
    s.T_steam = steam_tsat(u.steam_P)
    s.latent = steam_latent(s.T_steam)
    s.steam_mass = Q / s.latent * 3600.0
    s.dT = s.T_steam - T_proc
    if s.dT <= 0.0:
        s.warnings.append("Steam is not hotter than the bottoms: raise the steam pressure.")
        return s
    s.area = Q * 1000.0 / (u.U * s.dT)
    if s.dT < REB_DT_LOW:
        s.warnings.append(f"Driving force below {REB_DT_LOW:g} K: large area; consider "
                          "higher-pressure steam.")
    elif s.dT > REB_DT_HIGH:
        s.warnings.append(f"Driving force above {REB_DT_HIGH:g} K: risk of film boiling "
                          "and fouling; consider lower-pressure steam.")
    return s


def size_from_result(result, cond: CondenserUtility, reb: ReboilerUtility):
    """Size both exchangers for a ColumnResult."""
    c = size_condenser(result.Qc, float(result.T[1]), float(result.T[0]), cond)
    r = size_reboiler(result.Qr, float(result.T[-1]), reb)
    return c, r
