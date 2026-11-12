"""Column design: product targets in, stage count / feed stage / reflux out.

Simulation and design are kept apart on purpose:
  * simulation (`column.simulate`) - the column is given (stages, feed stage) and
    two specifications fix its operation;
  * design (`design_column`, this module) - the user gives the separation targets
    and a reflux margin R/Rmin; the program determines the column.

Procedure (binary mixtures):
  1. The two product targets fix D and the product compositions by mass balance.
  2. Shortcut estimate: Fenske - Underwood - Gilliland - Kirkbride (`shortcut`).
  3. Minimum reflux from the equilibrium curve (constant molar overflow), with
     tangent-pinch checks in both sections (`min_reflux_binary`). Unlike
     Underwood's constant-volatility result this also holds for strongly
     non-ideal mixtures such as ethanol - water. Design reflux R = (R/Rmin) * Rmin.
  4. Smallest stage count whose rigorous MESH solution at that R and D meets the
     targets (one inner solve per trial; feed at the Kirkbride position).
  5. Feed stage moved to the one with the best separation; fewer stages are tried
     again with the improved feed location.
  6. Final reflux: the R at which the designed column meets the targets exactly
     (at most the design R, because the stage count is rounded up).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..core.stream import Stream
from ..core.thermo import IdealThermo
from .column import (ColumnConfig, ColumnError, ColumnResult, Spec, _check_azeotrope,
                     _mass_balance_D, _spec_value, simulate, solve_RD)
from .shortcut import ShortcutError, ShortcutResult, feed_q, shortcut

TOP_KINDS = ("dist_molefrac", "dist_recovery")     # light key in the distillate
BOTTOM_KINDS = ("bott_molefrac", "bott_recovery")  # heavy key in the bottoms
MAX_STAGES = 200                                   # incl. condenser and reboiler
R_TOL = 1e-7                                       # relative tolerance on final R


@dataclass
class DesignTargets:
    top_kind: str = "dist_molefrac"
    top_value: float = 0.95
    bott_kind: str = "bott_molefrac"
    bott_value: float = 0.95
    r_factor: float = 1.3                 # design R / Rmin

    def specs(self, lk: int, hk: int) -> list[Spec]:
        return [Spec(self.top_kind, self.top_value, lk),
                Spec(self.bott_kind, self.bott_value, hk)]


@dataclass
class DesignTrial:
    step: str               # "stages" | "feed"
    n_stages: int
    feed_stage: int
    top: float              # achieved top target quantity at the design R
    bottom: float
    ok: bool                # both targets met


@dataclass
class DesignResult:
    lk: int
    hk: int
    targets: DesignTargets
    shortcut: ShortcutResult | None     # FUG estimate (None if it failed)
    r_min: float                        # equilibrium-curve minimum reflux
    r_min_underwood: float | None
    r_design: float                     # (R/Rmin) * Rmin, used to size the column
    n_stages: int                       # incl. condenser and reboiler
    feed_stage: int
    column: ColumnResult                # rigorous solution of the designed column
    trials: list = field(default_factory=list)
    messages: list = field(default_factory=list)

    @property
    def r_ratio(self) -> float:
        return self.column.R / self.r_min


class _Found(Exception):
    """Early exit from the feed-stage search: this feed stage meets the targets."""

    def __init__(self, feed: int):
        super().__init__(feed)
        self.feed = feed


# --------------------------------------------------------- minimum reflux
def _eq_curve(thermo: IdealThermo, P: float, i: int, n: int = 801):
    xs = np.linspace(0.0, 1.0, n)
    X = np.zeros((n, 2))
    X[:, i] = xs
    X[:, 1 - i] = 1.0 - xs
    T = thermo.bubble_T(X, np.full(n, P))
    Y = thermo.K(T, np.full(n, P), X) * X
    ys = Y[:, i] / Y.sum(axis=1)
    return xs, ys


def _q_intersect(xs, ys, z, q, line_slope=None, line_pt=None):
    """x where the q-line meets the equilibrium curve (line_slope None) or a line."""
    if line_slope is not None:
        # operating line y = yp + s (x - xp) against q-line
        xp, yp = line_pt
        if abs(q - 1.0) < 1e-9:
            x = z
        else:
            # (q x - z)/(q - 1) = yp + s (x - xp)
            a = q / (q - 1.0) - line_slope
            x = (yp - line_slope * xp + z / (q - 1.0)) / a
        y = yp + line_slope * (x - xp)
        return x, y
    if abs(q - 1.0) < 1e-9:
        return z, float(np.interp(z, xs, ys))
    yq = (q * xs - z) / (q - 1.0)
    g = ys - yq
    k = np.where(np.sign(g[:-1]) * np.sign(g[1:]) <= 0)[0]
    if len(k) == 0:
        raise ColumnError("The q-line does not cross the equilibrium curve.")
    # the physically relevant crossing is the one nearest the feed composition
    j = k[np.argmin(np.abs(xs[k] - z))]
    t = g[j] / (g[j] - g[j + 1])
    x = xs[j] + t * (xs[j + 1] - xs[j])
    return x, float(np.interp(x, xs, ys))


def min_reflux_binary(thermo: IdealThermo, feed: Stream, lk: int, xd: float, xb: float,
                      P: float, q: float | None = None, n: int = 801) -> float:
    """Minimum reflux ratio for a binary column (constant molar overflow).

    xd, xb: light-key mole fractions of the distillate and bottoms. The rectifying
    operating line through (xd, xd) may not cross the equilibrium curve anywhere
    between the feed pinch and xd (tangent pinch), and neither may the stripping line
    through (xb, xb). Returns the smallest R satisfying both.
    """
    if thermo.nc != 2:
        raise ColumnError("min_reflux_binary needs a binary mixture.")
    q = feed_q(thermo, feed) if q is None else q
    z = float(feed.z[lk])
    xs, ys = _eq_curve(thermo, P, lk, n)
    xq, yq = _q_intersect(xs, ys, z, q)
    if not xb < xq < xd:
        raise ColumnError("Product targets do not bracket the feed.")

    # rectifying section: slope L/V of the line from (xd, xd) touching the curve
    m = (xs >= xq) & (xs < xd)
    s_r = max((xd - yq) / (xd - xq),
              float(np.max((xd - ys[m]) / (xd - xs[m]))) if m.any() else 0.0)
    # stripping section: line from (xb, xb) to where the rectifying line meets the
    # q-line must stay below the curve; if not, the stripping pinch sets Rmin
    xi, yi = _q_intersect(xs, ys, z, q, s_r, (xd, xd))
    s_s = (yi - xb) / (xi - xb)
    m = (xs > xb) & (xs <= xi)
    if m.any():
        s_s_max = float(np.min((ys[m] - xb) / (xs[m] - xb)))
        if s_s > s_s_max:
            xi, yi = _q_intersect(xs, ys, z, q, s_s_max, (xb, xb))
            s_r = max(s_r, (xd - yi) / (xd - xi))
    if not 0.0 < s_r < 1.0:
        raise ColumnError("No minimum reflux: the targets cannot be reached by "
                          "distillation at this pressure (azeotrope or pinch).")
    return s_r / (1.0 - s_r)


# ------------------------------------------------------------------ design
def _feed_at(phi: float, n_stages: int, total: bool) -> int:
    """Feed stage (column numbering) with a fraction phi of the equilibrium stages above."""
    n_eq = n_stages - 1 if total else n_stages
    f = int(round(phi * n_eq)) + (2 if total else 1)
    return min(max(f, 2), n_stages - 1)


def _validate(thermo, targets: DesignTargets):
    if thermo.nc != 2:
        raise ColumnError("Column design currently supports binary mixtures.")
    if targets.top_kind not in TOP_KINDS or targets.bott_kind not in BOTTOM_KINDS:
        raise ColumnError("Design targets: light key in the distillate and heavy key "
                          "in the bottoms, as mole fraction or recovery.")
    for v, what in ((targets.top_value, "Distillate target"),
                    (targets.bott_value, "Bottoms target")):
        if v is None or not 0.0 < v < 1.0:
            raise ColumnError(f"{what} must be between 0 and 1.")
    if targets.r_factor is None or targets.r_factor <= 1.0:
        raise ColumnError("R/Rmin must be greater than 1.")


def design_column(thermo: IdealThermo, feed: Stream, targets: DesignTargets,
                  condenser: str = "total", p_top: float = 101.325, dp_stage: float = 0.0,
                  log=lambda m: None) -> DesignResult:
    _validate(thermo, targets)
    total = condenser == "total"
    lk = int(np.argmin(thermo.tb))
    hk = 1 - lk
    specs = targets.specs(lk, hk)
    names = thermo.names
    messages = []

    # 1. mass balance fixes D and the product compositions
    probe = ColumnConfig(n_stages=3, feed_stage=2, condenser=condenser, p_top=p_top,
                         dp_stage=dp_stage)
    probe.validate()
    balance = _mass_balance_D(specs, feed, 2)
    D, d_lk = balance
    F = feed.flow
    f_lk, f_hk = F * feed.z[lk], F * feed.z[hk]
    xd, xb = d_lk / D, (f_lk - d_lk) / (F - D)
    if not xb < feed.z[lk] < xd:
        raise ColumnError(
            f"The targets put {names[lk]} at x = {xd:.4g} in the distillate and "
            f"{xb:.4g} in the bottoms; the feed ({feed.z[lk]:.4g}) must lie between them.")
    log(f"Design: D = {D:.5g} kmol/h, x {names[lk]}: distillate {xd:.5g}, bottoms {xb:.5g}")

    # 2. shortcut estimate
    rec_lk = d_lk / f_lk
    rec_hk = (f_hk - (D - d_lk)) / f_hk
    fug, r_uw = None, None
    try:
        p_est = p_top + dp_stage * 20
        fug = shortcut(thermo, feed, p_top, p_est, lk, hk, rec_lk, rec_hk,
                       targets.r_factor, condenser)
        r_uw = fug.r_min
        phi = fug.n_rect / fug.n_theoretical
        n0 = max(fug.n_stages_column, 3)
        log(f"Shortcut (FUG): Nmin = {fug.n_min:.2f}, Rmin (Underwood) = {fug.r_min:.4g}, "
            f"{fug.n_stages_column} stages, feed stage {fug.feed_stage_column}")
    except ShortcutError as exc:
        phi, n0 = 0.5, 10
        messages.append(f"Shortcut estimate not available ({exc}); starting from "
                        f"{n0} stages.")
        log(messages[-1])

    # 3. minimum reflux and design reflux
    cfg0 = ColumnConfig(n_stages=max(n0, 3), feed_stage=_feed_at(phi, max(n0, 3), total),
                        condenser=condenser, p_top=p_top, dp_stage=dp_stage)
    _check_azeotrope(thermo, cfg0, feed, specs, balance)
    P_mean = p_top + 0.5 * dp_stage * (n0 - 1)
    r_min = min_reflux_binary(thermo, feed, lk, xd, xb, P_mean)
    r_des = targets.r_factor * r_min
    log(f"Minimum reflux (equilibrium curve) = {r_min:.4g}; design R = "
        f"{targets.r_factor:g} x Rmin = {r_des:.4g}")

    trials: list[DesignTrial] = []
    cache: dict = {}

    def cfg_for(n, nf):
        return ColumnConfig(n_stages=n, feed_stage=nf, condenser=condenser, p_top=p_top,
                            dp_stage=dp_stage)

    def trial(n, nf, step):
        key = (n, nf)
        if key not in cache:
            try:
                s = solve_RD(thermo, feed, cfg_for(n, nf), r_des, D)
                good = s["converged"] and not s["infeasible"]
            except Exception:  # noqa: BLE001 - a failed trial is just "not met"
                s, good = None, False
            if good:
                top = _spec_value(s, feed, specs[0], total)
                bot = _spec_value(s, feed, specs[1], total)
                ok = top >= specs[0].value * (1 - 1e-12) and bot >= specs[1].value * (1 - 1e-12)
                # separation measure for the feed-stage search
                sep = (math.log(top / max(1 - top, 1e-300))
                       + math.log(bot / max(1 - bot, 1e-300)))
            else:
                top = bot = float("nan")
                ok, sep = False, -math.inf
            cache[key] = (ok, sep)
            trials.append(DesignTrial(step, n, nf, top, bot, ok))
        return cache[key]

    def ok_n(n, nf=None):
        return trial(n, _feed_at(phi, n, total) if nf is None else nf, "stages")[0]

    # 4. smallest stage count meeting the targets at the design reflux
    def min_stages(start, lo=2):
        """Smallest n (> lo) meeting the targets with the feed at fraction phi."""
        if ok_n(start):
            hi = start
        else:
            lo, hi, n = max(lo, start), None, start
            while hi is None:
                n = min(int(math.ceil(n * 1.5)) + 1, MAX_STAGES)
                if ok_n(n):
                    hi = n
                elif n >= MAX_STAGES:
                    raise ColumnError(
                        f"The targets are not reached with {MAX_STAGES} stages at R = "
                        f"{r_des:.4g} ({targets.r_factor:g} x Rmin). Raise R/Rmin or relax "
                        "the targets.")
                else:
                    lo = n
        while hi - lo > 1:
            mid = (hi + lo) // 2
            if mid >= 3 and ok_n(mid):
                hi = mid
            else:
                lo = mid
        return hi

    # 5. feed stage with the best separation. Separation is unimodal in the feed
    #    position: integer ternary search. With stop_on_ok it returns as soon as
    #    any feed stage meets the targets (feasibility test), else None.
    def best_feed(n, start, stop_on_ok=False):
        lo, hi = 2, n - 1

        def sep(f):
            ok, s = trial(n, f, "feed")
            if ok and stop_on_ok:
                raise _Found(f)
            return s
        try:
            sep(min(max(start, lo), hi))
            while hi - lo > 2:
                m1 = lo + (hi - lo) // 3
                m2 = hi - (hi - lo) // 3
                s1, s2 = sep(m1), sep(m2)
                if s1 < s2:
                    lo = m1 + 1
                elif s1 > s2:
                    hi = m2 - 1
                else:
                    lo, hi = m1, m2
            best = max(range(lo, hi + 1), key=lambda f: (sep(f), -abs(f - start)))
        except _Found as hit:
            return hit.feed
        return None if stop_on_ok else best

    def frac(n, nf):
        return (nf - (2 if total else 1)) / (n - 1 if total else n)

    n_des = min_stages(n0)
    log(f"Stage search (shortcut feed location): {n_des} stages meet the targets "
        f"at R = {r_des:.4g}")
    # fewest stages when the feed stage is free: bisection on n, the feasibility of
    # n being "some feed stage meets the targets"
    nf_des = best_feed(n_des, _feed_at(phi, n_des, total))
    phi = frac(n_des, nf_des)
    lo, hi = 2, n_des
    if n_des > 3:       # usually the answer already: try one stage fewer first
        hit = best_feed(n_des - 1, _feed_at(phi, n_des - 1, total), stop_on_ok=True)
        if hit is None:
            lo = n_des - 1
        else:
            hi, phi = n_des - 1, frac(n_des - 1, hit)
    while hi - lo > 1:
        mid = (hi + lo) // 2
        hit = best_feed(mid, _feed_at(phi, mid, total), stop_on_ok=True) if mid >= 3 else None
        if hit is None:
            lo = mid
        else:
            hi, phi = mid, frac(mid, hit)
    if hi < n_des:
        n_des = hi
        nf_des = best_feed(n_des, _feed_at(phi, n_des, total))
    log(f"Feed stage search: feed on stage {nf_des} of {n_des}")
    if n_des >= MAX_STAGES:
        messages.append(f"WARNING: the design reached the {MAX_STAGES}-stage limit.")

    # 6. reflux at which the designed column meets the targets exactly
    cfg = cfg_for(n_des, nf_des)
    spec = specs[0]

    def solve_at(R, init):
        s = solve_RD(thermo, feed, cfg, R, D, init=init)
        good = s["converged"] and not s["infeasible"]
        return s, good and _spec_value(s, feed, spec, total) >= spec.value

    s_hi, met = solve_at(r_des, None)
    if not met:                         # cannot happen unless the solve is fragile
        raise ColumnError("The designed column did not reproduce the targets; "
                          "try a larger R/Rmin.")
    r_hi, r_lo = r_des, None
    R = r_des
    for _ in range(40):                 # step down until the targets are missed
        R *= 0.95
        if R <= 0.5 * r_min:
            break
        s, met = solve_at(R, s_hi)
        if met:
            r_hi, s_hi = R, s
        else:
            r_lo = R
            break
    if r_lo is not None:
        while (r_hi - r_lo) > R_TOL * r_hi:
            R = math.sqrt(r_hi * r_lo)
            s, met = solve_at(R, s_hi)
            if met:
                r_hi, s_hi = R, s
            else:
                r_lo = R
    log(f"Designed column: {n_des} stages, feed stage {nf_des}, R = {r_hi:.5g} "
        f"(R/Rmin = {r_hi / r_min:.3f})")

    # final rigorous result in the standard form used by the GUI
    res = simulate(thermo, feed, cfg, [Spec("reflux_ratio", r_hi), Spec("distillate_rate", D)],
                   log=log)
    res.spec_report = [(s, _spec_value(_as_sol(res), feed, s, total)) for s in specs]
    res.messages = messages + res.messages
    return DesignResult(lk, hk, targets, fug, r_min, r_uw, r_des, n_des, nf_des, res,
                        trials, messages)


def _as_sol(res: ColumnResult) -> dict:
    """The fields `_spec_value` reads, from a ColumnResult."""
    return dict(R=res.R, D=res.D, B=res.B, V=res.V, x=res.x, y=res.y, Qc=res.Qc, Qr=res.Qr)
