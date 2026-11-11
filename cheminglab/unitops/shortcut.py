"""Shortcut column design: Fenske - Underwood - Gilliland (+ Kirkbride).

Gives minimum stages, minimum reflux, the actual number of stages at a chosen
R/Rmin and an estimate of the feed location. Results are reported both as
theoretical stages and in the rigorous-column numbering (condenser = 1).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.optimize import brentq

from ..core.stream import Stream
from ..core.thermo import IdealThermo


class ShortcutError(RuntimeError):
    pass


@dataclass
class ShortcutResult:
    lk: int
    hk: int
    alpha_top: float
    alpha_bottom: float
    alpha_avg: float
    q: float
    n_min: float
    r_min: float
    r: float
    n_theoretical: float      # equilibrium stages incl. partial reboiler
    n_rect: float
    n_strip: float
    n_stages_column: int      # rigorous numbering incl. condenser & reboiler
    feed_stage_column: int
    D: float
    B: float
    xD: np.ndarray
    xB: np.ndarray
    T_top: float
    T_bottom: float


def gilliland_molokanov(X: float) -> float:
    """Y = (N - Nmin)/(N + 1) as function of X = (R - Rmin)/(R + 1)."""
    if X <= 0:
        return 0.0
    return 1.0 - math.exp((1 + 54.4 * X) / (11 + 117.2 * X) * (X - 1) / math.sqrt(X))


def _azeo_msg(thermo: IdealThermo, P: float, lk: int) -> str:
    az = thermo.azeotrope(P) if thermo.nc == 2 else None
    msg = ("The light key is not more volatile than the heavy key at one of the "
           "product compositions, so this split is not possible by simple distillation.")
    if az is not None:
        x_lk = az[0] if lk == 0 else 1 - az[0]
        msg += (f" An azeotrope exists at x({thermo.names[lk]}) = {x_lk:.4f}, "
                f"T = {az[1] - 273.15:.2f} °C. Choose recoveries that keep the distillate "
                "on the feed side of the azeotrope.")
    return msg


def feed_q(thermo: IdealThermo, feed: Stream) -> float:
    """Thermal condition q = (H_sat.vap - h_F) / (H_sat.vap - h_sat.liq)."""
    Tb = thermo.bubble_T(feed.z, feed.P)[0]
    Td = thermo.dew_T(feed.z, feed.P)[0]
    hl = float(thermo.hL(Tb, feed.z))
    hv = float(thermo.hV(Td, feed.z))
    return (hv - feed.h) / (hv - hl)


def shortcut(thermo: IdealThermo, feed: Stream, p_top: float, p_bottom: float,
             lk: int, hk: int, rec_lk: float, rec_hk: float, r_factor: float,
             condenser: str = "total") -> ShortcutResult:
    """rec_lk: fraction of light key to distillate; rec_hk: of heavy key to bottoms."""
    if lk == hk:
        raise ShortcutError("Light and heavy key must be different components.")
    if thermo.tb[lk] >= thermo.tb[hk]:
        raise ShortcutError("Light key must be more volatile than the heavy key.")
    if not (0 < rec_lk < 1 and 0 < rec_hk < 1):
        raise ShortcutError("Key recoveries must be between 0 and 1.")
    if r_factor <= 1.0:
        raise ShortcutError("R/Rmin must be greater than 1.")

    f = feed.flow * feed.z
    d = np.zeros_like(f)
    for i in range(thermo.nc):          # non-keys: sharp split by volatility
        if i == lk:
            d[i] = rec_lk * f[i]
        elif i == hk:
            d[i] = (1 - rec_hk) * f[i]
        elif thermo.tb[i] < thermo.tb[lk]:
            d[i] = f[i]
    b = f - d
    D, B = d.sum(), b.sum()
    xD, xB = d / D, b / B

    total = condenser == "total"
    T_top = (thermo.bubble_T(xD, p_top) if total else thermo.dew_T(xD, p_top))[0]
    T_bot = thermo.bubble_T(xB, p_bottom)[0]
    # relative volatilities at the product compositions (include gamma for NRTL)
    a_top = thermo.rel_volatility(T_top, xD, hk)
    a_bot = thermo.rel_volatility(T_bot, xB, hk)
    if a_top[lk] <= 1.0 or a_bot[lk] <= 1.0:
        raise ShortcutError(_azeo_msg(thermo, p_top, lk))
    alpha = np.sqrt(a_top * a_bot)
    a_lk = alpha[lk]

    # Fenske
    n_min = math.log((d[lk] / b[lk]) * (b[hk] / d[hk])) / math.log(a_lk)

    # Underwood (theta between alpha_HK = 1 and alpha_LK)
    q = feed_q(thermo, feed)
    g = lambda th: np.sum(alpha * feed.z / (alpha - th)) - (1.0 - q)
    eps = 1e-9
    try:
        theta = brentq(g, 1.0 + eps, a_lk - eps, xtol=1e-14)
    except ValueError as exc:
        raise ShortcutError("Underwood root not found (check feed condition).") from exc
    r_min = float(np.sum(alpha * xD / (alpha - theta)) - 1.0)
    if r_min <= 0:
        raise ShortcutError("Computed minimum reflux is not positive.")
    r = r_factor * r_min

    # Gilliland (Molokanov form)
    X = (r - r_min) / (r + 1.0)
    Y = gilliland_molokanov(X)
    n = (Y + n_min) / (1.0 - Y)

    # Kirkbride feed location
    ratio = ((feed.z[hk] / feed.z[lk]) * (xB[lk] / xD[hk]) ** 2 * (B / D)) ** 0.206
    n_strip = n / (1.0 + ratio)
    n_rect = n - n_strip

    # convert to rigorous numbering (stage 1 = condenser, last = reboiler)
    n_eq = math.ceil(n - 1e-9)
    if total:
        n_col = n_eq + 1
        feed_col = int(round(n_rect)) + 2
    else:
        n_col = n_eq
        feed_col = int(round(n_rect)) + 1
    feed_col = min(max(feed_col, 2), n_col - 1)

    return ShortcutResult(lk, hk, float(a_top[lk]), float(a_bot[lk]), float(a_lk),
                          float(q), float(n_min), r_min, float(r), float(n),
                          float(n_rect), float(n_strip), int(n_col), int(feed_col),
                          float(D), float(B), xD, xB, float(T_top), float(T_bot))
