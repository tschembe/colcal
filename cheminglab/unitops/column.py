"""Rigorous equilibrium-stage distillation column (MESH equations).

Stage numbering (same convention as most commercial simulators):
    stage 1      = condenser (total or partial)
    stage 2..N-1 = trays
    stage N      = reboiler (partial, equilibrium stage)

Inner solver: Wang-Henke bubble-point method for a given reflux ratio R and
distillate rate D (Seader & Henley, Separation Process Principles, ch. 10):
  1. component balances -> tridiagonal system per component (Thomas)
  2. new stage temperatures from bubble-point equations
  3. vapour flows from stage energy balances
Outer solver: any pair of column specifications is converted to (R, D) by a
bounded least-squares search on (ln R, logit D/F).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import brentq, least_squares

from ..core.stream import Stream
from ..core.thermo import IdealThermo, ThermoError


WH_STALL_RATIO = 0.9    # Wang-Henke hands over to Newton if dT stops shrinking


class ColumnError(RuntimeError):
    pass


# ---------------------------------------------------------------- specs
SPEC_KINDS = {
    # key: (label, needs component, quantity type for display)
    "reflux_ratio": ("Reflux ratio (molar)", False, "none"),
    "distillate_rate": ("Distillate rate", False, "molarflow"),
    "bottoms_rate": ("Bottoms rate", False, "molarflow"),
    "boilup_ratio": ("Boil-up ratio (V/B)", False, "none"),
    "dist_molefrac": ("Distillate mole fraction", True, "none"),
    "bott_molefrac": ("Bottoms mole fraction", True, "none"),
    "dist_recovery": ("Recovery in distillate", True, "none"),
    "bott_recovery": ("Recovery in bottoms", True, "none"),
    "condenser_duty": ("Condenser duty", False, "duty"),
    "reboiler_duty": ("Reboiler duty", False, "duty"),
}


@dataclass
class Spec:
    kind: str
    value: float
    component: int = 0

    def describe(self, comp_names=None) -> str:
        lbl = SPEC_KINDS[self.kind][0]
        if SPEC_KINDS[self.kind][1] and comp_names:
            lbl += f" of {comp_names[self.component]}"
        return lbl


@dataclass
class ColumnConfig:
    n_stages: int = 20          # including condenser and reboiler
    feed_stage: int = 10        # 1-based
    condenser: str = "total"    # "total" | "partial"
    p_top: float = 101.325      # condenser pressure, kPa
    dp_stage: float = 0.0       # pressure drop per stage, kPa

    def validate(self):
        if self.n_stages < 3:
            raise ColumnError("Column needs at least 3 stages "
                              "(condenser + 1 tray + reboiler).")
        if not 2 <= self.feed_stage <= self.n_stages:
            raise ColumnError(f"Feed stage must be between 2 and {self.n_stages}.")
        if self.condenser not in ("total", "partial"):
            raise ColumnError("Condenser must be 'total' or 'partial'.")
        if self.p_top <= 0:
            raise ColumnError("Top pressure must be positive.")

    def pressures(self) -> np.ndarray:
        return self.p_top + self.dp_stage * np.arange(self.n_stages)


@dataclass
class ColumnResult:
    converged: bool
    iterations: int
    R: float
    D: float
    B: float
    T: np.ndarray
    P: np.ndarray
    x: np.ndarray
    y: np.ndarray
    L: np.ndarray
    V: np.ndarray
    Qc: float                   # kW, heat removed (positive)
    Qr: float                   # kW, heat added (positive)
    boilup: float
    distillate: Stream
    bottoms: Stream
    feed: Stream
    config: ColumnConfig
    mesh_residual: float = 0.0
    spec_report: list = field(default_factory=list)
    messages: list = field(default_factory=list)


# ---------------------------------------------------------------- helpers
def _thomas(a, b, c, d):
    """Solve tridiagonal system; a[0] and c[-1] unused."""
    n = len(d)
    cp = np.empty(n)
    dp = np.empty(n)
    cp[0] = c[0] / b[0]
    dp[0] = d[0] / b[0]
    for i in range(1, n):
        m = b[i] - a[i] * cp[i - 1]
        cp[i] = c[i] / m if i < n - 1 else 0.0
        dp[i] = (d[i] - a[i] * dp[i - 1]) / m
    x = np.empty(n)
    x[-1] = dp[-1]
    for i in range(n - 2, -1, -1):
        x[i] = dp[i] - cp[i] * x[i + 1]
    return x


def _rough_split(thermo: IdealThermo, feed: Stream, D: float):
    """Estimate product compositions by sending the lightest material up."""
    order = np.argsort(thermo.tb)
    f = feed.flow * feed.z
    d = np.zeros_like(f)
    room = D
    for i in order:
        take = min(f[i], room)
        d[i] = take
        room -= take
    b = f - d
    eps = 1e-6
    xd = (d + eps) / (d + eps).sum()
    xb = (b + eps) / (b + eps).sum()
    return xd, xb


# ------------------------------------------------------- inner (R, D) solve
def solve_RD(thermo: IdealThermo, feed: Stream, cfg: ColumnConfig, R: float,
             D: float, init: dict | None = None, tol=1e-10, maxit=600,
             _level: int = 0) -> dict:
    """Wang-Henke solution for fixed reflux ratio and distillate rate."""
    N, nc = cfg.n_stages, thermo.nc
    fs = cfg.feed_stage - 1
    P = cfg.pressures()
    F = np.zeros(N)
    F[fs] = feed.flow
    total = cfg.condenser == "total"
    if not 0.0 < D < feed.flow:
        raise ColumnError("Distillate rate must lie between 0 and the feed rate.")
    if R <= 0.0:
        raise ColumnError("Reflux ratio must be positive.")

    U = np.zeros(N)
    V0 = 0.0 if total else D
    if total:
        U[0] = D
    S = np.cumsum(F - U)            # S_j = sum_{m<=j} (F_m - U_m)

    # ---- initial guesses
    if init is not None and len(init["T"]) == N:
        T = init["T"].copy()
        V = init["V"].copy()
        x = init["x"].copy()
        V[1] = (R + 1.0) * D
    else:
        xd, xb = _rough_split(thermo, feed, D)
        t_top = (thermo.bubble_T(xd, P[0]) if total else thermo.dew_T(xd, P[0]))[0]
        t_bot = thermo.bubble_T(xb, P[-1])[0]
        T = np.linspace(t_top, t_bot, N)
        w = np.linspace(0.0, 1.0, N)[:, None]
        x = (1.0 - w) * xd + w * xb        # liquid composition guess (for gamma)
        q = 1.0 - feed.vf
        V = np.full(N, (R + 1.0) * D)
        V[fs + 1:] = max((R + 1.0) * D - (1.0 - q) * feed.flow, 1e-3 * feed.flow)
    V[0] = V0
    V[1] = (R + 1.0) * D

    hF = feed.h
    converged = False
    warm = init is not None and len(init["T"]) == N
    start = (x.copy(), T.copy(), V.copy())
    dT_hist = []
    clamped = False
    it = 0
    for it in range(1, maxit + 1):
        L = V[1:].tolist() + [0.0]
        L = np.array(L) + S - V0          # L_j = V_{j+1} + S_j - V0
        K = thermo.K(T, P, x)              # (N, nc); gamma at previous x

        # ---- M equations: tridiagonal per component
        x = np.empty((N, nc))
        Vn = np.append(V[1:], 0.0)         # V_{j+1}
        Lp = np.insert(L[:-1], 0, 0.0)     # L_{j-1}
        for i in range(nc):
            a = Lp
            b = -(L + U + V * K[:, i])
            c = np.append(Vn[:-1] * K[1:, i], 0.0)
            d = -F * feed.z[i]
            x[:, i] = _thomas(a, b, c, d)
        x = np.clip(x, 0.0, None)
        x /= x.sum(axis=1, keepdims=True)

        # ---- S + E: bubble-point temperatures
        x_prev = start[0] if it == 1 else x_good
        try:
            if not np.all(np.isfinite(x)):
                raise ThermoError("non-finite composition")
            T_new = thermo.bubble_T(x, P, T0=T)
        except ThermoError:
            x = x_prev          # diverging from a poor guess: let Newton take over
            break
        x_good = x
        K = thermo.K(T_new, P, x)
        y = K * x
        y /= y.sum(axis=1, keepdims=True)

        # ---- H: energy balances give V_{j+1}, j = 1 .. N-2
        hL = thermo.hL(T_new, x)
        hV = thermo.hV(T_new, y)
        V_new = V.copy()
        for j in range(1, N - 1):
            Lm1 = V_new[j] + S[j - 1] - V0
            num = (V_new[j] * hV[j] + U[j] * hL[j] - Lm1 * hL[j - 1]
                   - F[j] * hF + (S[j] - V0) * hL[j])
            den = hV[j + 1] - hL[j]
            V_new[j + 1] = num / den
        clamped = bool(np.any(V_new[2:] <= 0.0))
        V_new[2:] = np.maximum(V_new[2:], 1e-8 * feed.flow)

        dT = np.max(np.abs(T_new - T))
        dV = np.max(np.abs(V_new - V) / np.maximum(V_new, 1e-12)) if N > 2 else 0.0
        T, V = T_new, V_new
        if dT < tol and dV < tol:
            converged = not clamped
            break
        dT_hist.append(dT)
        if it >= 60 and max(dT_hist[-20:]) > WH_STALL_RATIO * max(dT_hist[-40:-20]):
            break       # not settling (non-ideal pinch): hand over to Newton

    method = "Wang-Henke"
    if (not converged and not clamped and np.all(np.isfinite(x))
            and _mesh_max(thermo, feed, P, F, U, S, V0, x, T, V) < MESH_TOL):
        converged = True    # slow tail (e.g. ultra-pure products), already accurate
    if not converged:
        # strongly non-ideal / pinched columns: simultaneous Newton on all MESH eqs
        wh_state = (x.copy(), T.copy(), V.copy())
        nfev = 0
        ok = False
        attempts = [("newton", start)] if warm else []
        attempts.append(("newton", wh_state))
        # nesting level: 0 = top, 1 = inside D-continuation, 2 = inside homotopy.
        # Homotopy may run inside continuation, but nothing nests inside itself.
        if _level <= 1 and hasattr(thermo, "scaled"):
            attempts.append(("homotopy", None))
        if _level == 0:
            attempts.append(("continuation", None))
        for kind, guess in attempts:
            if kind == "newton":
                res = _mesh_newton(thermo, feed, P, F, U, S, V0, *guess)
            elif kind == "homotopy":
                res = _homotopy(thermo, feed, cfg, R, D, P, F, U, S, V0)
            else:
                res = _continue_D(thermo, feed, cfg, R, D, P, F, U, S, V0)
            nfev += res[4]
            if res[0]:
                ok, x, T, V = res[0], res[1], res[2], res[3]
                method = {"newton": "Newton (simultaneous MESH)",
                          "homotopy": "Newton + NRTL homotopy",
                          "continuation": "Newton + continuation in D"}[kind]
                break
        if not ok:
            x, T, V = wh_state
            method = "Wang-Henke (not converged)"
        it += nfev
        converged = ok
        K = thermo.K(T, P, x)
        y = K * x
        y /= y.sum(axis=1, keepdims=True)
    infeasible = bool(np.any(V[1:] <= 1e-6 * feed.flow))

    L = np.append(V[1:], 0.0) + S - V0
    B = feed.flow - D
    hL = thermo.hL(T, x)
    hV = thermo.hV(T, y)
    hD = hL[0] if total else hV[0]
    Qc = (V[1] * hV[1] - L[0] * hL[0] - D * hD) / 3600.0          # kW
    Qr = (D * hD + B * hL[-1] + Qc * 3600.0 - feed.flow * hF) / 3600.0
    return dict(T=T, P=P, x=x, y=y, L=L, V=V, R=R, D=D, B=B, Qc=Qc, Qr=Qr,
                converged=converged and not infeasible, iterations=it, U=U, F=F,
                method=method, infeasible=infeasible)


def _continue_D(thermo, feed, cfg, R, D, P, F, U, S, V0):
    """Converge at a nearby distillate rate, then march D to the target."""
    nfev = 0
    for factor in (0.9, 1.1, 0.8, 1.2):
        Da = D * factor
        if not 0.0 < Da < feed.flow:
            continue
        s = solve_RD(thermo, feed, cfg, R, Da, _level=1)
        nfev += s["iterations"]
        if not s["converged"]:
            continue
        x, T, V, Dc = s["x"], s["T"], s["V"], Da
        step = D - Da
        while abs(Dc - D) > 1e-14 * D:
            Dn = Dc + step if abs(step) < abs(D - Dc) else D
            Un = U.copy()
            Vn0 = V0
            if cfg.condenser == "total":
                Un[0] = Dn
            else:
                Vn0 = Dn
            Sn = np.cumsum(F - Un)
            Vg = V.copy()
            Vg[0], Vg[1] = Vn0, (R + 1.0) * Dn
            ok, xn, Tn, Vn, n = _mesh_newton(thermo, feed, P, F, Un, Sn, Vn0, x, T, Vg)
            nfev += n
            if ok:
                x, T, V, Dc = xn, Tn, Vn, Dn
                step *= 1.5
            else:
                step /= 2.0
                if abs(step) < 1e-6 * D:
                    break
        else:
            return True, x, T, V, nfev
    return False, None, None, None, nfev


def _homotopy(thermo, feed, cfg, R, D, P, F, U, S, V0):
    """Continuation from the ideal solution (lam = 0) to full NRTL (lam = 1)."""
    base = solve_RD(thermo.scaled(0.0), feed, cfg, R, D, _level=2)
    nfev = base["iterations"]
    if not base["converged"]:
        return False, base["x"], base["T"], base["V"], nfev
    x, T, V = base["x"], base["T"], base["V"]
    lam, step = 0.0, 0.25
    while lam < 1.0:
        target = min(1.0, lam + step)
        ok, xn, Tn, Vn, n = _mesh_newton(thermo.scaled(target), feed, P, F, U, S, V0, x, T, V)
        nfev += n
        if ok:
            lam, x, T, V = target, xn, Tn, Vn
            step = min(step * 2.0, 0.5)
        else:
            step /= 2.0
            if step < 1.0 / 256:
                return False, x, T, V, nfev
    return True, x, T, V, nfev


MESH_TOL = 1e-6     # accepted max scaled MESH residual (engineering convergence)


def _h_scale(thermo, feed, T, x):
    return feed.flow * max(float(np.abs(thermo.hV(T, x)).max()), 1.0)


def _mesh_eqs(thermo, feed, P, F, U, S, V0, x, T, V, hscale):
    """Scaled MESH residuals with y = K x substituted.

    Returns (M (N, nc) component balances / F, S (N,) bubble-point sums - 1,
    H (N,) energy balances / (F h_scale), only interior stages meaningful).
    """
    nc = thermo.nc
    L = np.append(V[1:], 0.0) + S - V0
    K = thermo.K(T, P, x)
    y = K * x
    Lx_in = np.vstack([np.zeros(nc), (L[:, None] * x)[:-1]])
    Vy_in = np.vstack([(V[:, None] * y)[1:], np.zeros(nc)])
    M = (Lx_in + Vy_in + np.outer(F, feed.z) - (L + U)[:, None] * x - V[:, None] * y) / feed.flow
    Ssum = y.sum(axis=1) - 1.0
    hL = thermo.hL(T, x)
    hV = thermo.hV(T, y)
    H = (np.append(0.0, (L * hL)[:-1]) + np.append((V * hV)[1:], 0.0)
         + F * feed.h - (L + U) * hL - V * hV) / hscale
    return M, Ssum, H


def _mesh_max(thermo, feed, P, F, U, S, V0, x, T, V) -> float:
    M, Ssum, H = _mesh_eqs(thermo, feed, P, F, U, S, V0, x, T, V,
                           _h_scale(thermo, feed, T, x))
    return float(max(np.abs(M).max(), np.abs(Ssum).max(), np.abs(H[1:-1]).max()))


def _mesh_newton(thermo, feed, P, F, U, S, V0, x0, T0, Vinit, tol=1e-11, maxit=60,
                 verbose=False):
    """Solve all MESH equations simultaneously (Naphtali-Sandholm style Newton).

    Unknowns per stage j: x_j (nc), T_j, and V_j for j >= 2 (V_0, V_1 fixed by D, R).
    Equations per stage: nc component balances, the bubble-point summation
    sum K x = 1, and (stages 2..N-1 in 1-based numbering) the energy balance.
    Equilibrium y = K(T, x) x is substituted directly.

    Each stage couples only to its neighbours, so the Jacobian is built by
    finite differences with a 3-colouring of the stages (3*(nc+2) evaluations).
    Steps are bounded (|dT| <= 5 K, x stays positive) with a backtracking line
    search on the residual norm.
    """
    N, nc = len(T0), thermo.nc
    Ff = feed.flow
    Vfix = (V0, Vinit[1])
    hscale = _h_scale(thermo, feed, T0, x0)

    # ---- variable / row layout
    var_idx, rows_home, k = [], [], 0
    for j in range(N):
        nv = nc + 1 + (1 if j >= 2 else 0)
        var_idx.append(list(range(k, k + nv)))
        k += nv
    nvar = k
    for j in range(N):
        rows_home += [j] * (nc + 1) + ([j] if 1 <= j <= N - 2 else [])
    rows_home = np.array(rows_home)
    ix = np.array([v[:nc] for v in var_idx])                 # (N, nc)
    iT = np.array([v[nc] for v in var_idx])                  # (N,)
    iV = np.array([var_idx[j][nc + 1] for j in range(2, N)])  # (N-2,)

    def unpack(u):
        x = np.exp(u[ix])                  # ln x variables keep x > 0
        T = u[iT] * 100.0
        V = np.empty(N)
        V[0], V[1] = Vfix
        V[2:] = u[iV] * Ff
        return x, T, V

    def resid(u):
        x, T, V = unpack(u)
        M, Ssum, H = _mesh_eqs(thermo, feed, P, F, U, S, V0, x, T, V, hscale)
        out = []
        for j in range(N):
            out.extend(M[j])
            out.append(Ssum[j])
            if 1 <= j <= N - 2:
                out.append(H[j])
        return np.array(out)

    def jacobian(u, r0):
        J = np.zeros((nvar, nvar))
        for color in range(3):
            stages = [j for j in range(color, N, 3)]
            for kk in range(nc + 2):
                pert = [(j, var_idx[j][kk]) for j in stages if kk < len(var_idx[j])]
                if not pert:
                    continue
                up = u.copy()
                hs = {}
                for j, vi in pert:
                    h = 1e-7 * max(abs(u[vi]), 1.0)
                    up[vi] += h
                    hs[j] = (vi, h)
                dr = resid(up) - r0
                for row, home in enumerate(rows_home):
                    for p in (home - 1, home, home + 1):
                        if p in hs:
                            vi, h = hs[p]
                            J[row, vi] = dr[row] / h
                            break
        return J

    u = np.zeros(nvar)
    u[ix] = np.log(np.clip(x0, 1e-30, None))
    u[iT] = T0 / 100.0
    u[iV] = np.maximum(Vinit[2:], 1e-6 * Ff) / Ff
    with np.errstate(all="ignore"):
        r = resid(u)
        nfev = 1
        best_hist = []
        for _ in range(maxit):
            rn = np.abs(r).max()
            if not np.isfinite(rn):
                break
            if rn < tol:
                break
            best_hist.append(rn)
            if verbose:
                print(f"newton it {len(best_hist)}: |r| = {rn:.3e}, worst row "
                      f"{int(np.argmax(np.abs(r)))} (stage {rows_home[np.argmax(np.abs(r))] + 1})")
            if len(best_hist) > 12 and rn > 0.5 * best_hist[-12]:
                break           # stagnating: let the caller try something else
            J = jacobian(u, r)
            nfev += 3 * (nc + 2)
            # SVD least squares: trace components (x ~ 1e-20) make J nearly singular;
            # discarding negligible singular values keeps the direction meaningful
            du = np.linalg.lstsq(J, -r, rcond=1e-12)[0]
            # bound the step: |dT| <= 5 K, |d ln x| <= 2, V stays positive
            lam = 1.0
            dT = np.abs(du[iT]).max() * 100.0
            if dT > 5.0:
                lam = 5.0 / dT
            dlx = np.abs(du[ix]).max()
            if dlx > 2.0:
                lam = min(lam, 2.0 / dlx)
            neg = du[iV] < 0
            if np.any(neg):
                lam = min(lam, 0.9 * np.min(u[iV][neg] / -du[iV][neg]))
            f0 = np.dot(r, r)
            accepted = False
            for _ls in range(30):
                un = u + lam * du
                rn_vec = resid(un)
                nfev += 1
                if np.all(np.isfinite(rn_vec)) and np.dot(rn_vec, rn_vec) < f0 * (1 - 1e-4 * lam):
                    accepted = True
                    break
                lam *= 0.5
            if not accepted:
                break           # no descent along the Newton direction: give up cleanly
            u, r = un, rn_vec
    x, T, V = unpack(u)
    ok = bool(np.all(np.isfinite(r)) and np.abs(r).max() < MESH_TOL)
    x = np.clip(x, 0.0, None)
    x /= x.sum(axis=1, keepdims=True)
    return ok, x, T, V, nfev


def mesh_residual(thermo: IdealThermo, feed: Stream, cfg: ColumnConfig, s: dict) -> float:
    """Max scaled residual of the MESH equations (convergence check)."""
    N = cfg.n_stages
    T, P, x, y, L, V, U, F = (s[k] for k in ("T", "P", "x", "y", "L", "V", "U", "F"))
    K = thermo.K(T, P, x)
    Fz = np.outer(F, feed.z)
    Lx_in = np.vstack([np.zeros(thermo.nc), (L[:, None] * x)[:-1]])
    Vy_in = np.vstack([(V[:, None] * y)[1:], np.zeros(thermo.nc)])
    M = Lx_in + Vy_in + Fz - (L + U)[:, None] * x - V[:, None] * y
    E = y - K * x
    hL, hV = thermo.hL(T, x), thermo.hV(T, y)
    Hin = (np.append(0.0, (L * hL)[:-1]) + np.append((V * hV)[1:], 0.0)
           + F * feed.h - (L + U) * hL - V * hV)
    Hin[0] -= s["Qc"] * 3600.0
    Hin[-1] += s["Qr"] * 3600.0
    scale_m = feed.flow
    scale_h = feed.flow * max(abs(hV).max(), 1.0)
    E_mask = V > 0
    return float(max(np.abs(M).max() / scale_m,
                     np.abs(E[E_mask]).max() if E_mask.any() else 0.0,
                     np.abs(Hin).max() / scale_h))


# ------------------------------------------------------------- outer solve
def _spec_value(s: dict, feed: Stream, spec: Spec, total: bool) -> float:
    k, i = spec.kind, spec.component
    xd = s["x"][0] if total else s["y"][0]
    xb = s["x"][-1]
    if k == "reflux_ratio":
        return s["R"]
    if k == "distillate_rate":
        return s["D"]
    if k == "bottoms_rate":
        return s["B"]
    if k == "boilup_ratio":
        return s["V"][-1] / s["B"]
    if k == "dist_molefrac":
        return xd[i]
    if k == "bott_molefrac":
        return xb[i]
    if k == "dist_recovery":
        return s["D"] * xd[i] / (feed.flow * feed.z[i])
    if k == "bott_recovery":
        return s["B"] * xb[i] / (feed.flow * feed.z[i])
    if k == "condenser_duty":
        return s["Qc"]
    if k == "reboiler_duty":
        return s["Qr"]
    raise ColumnError(f"Unknown spec '{k}'")


def _spec_residual(achieved: float, spec: Spec) -> float:
    v = spec.value
    if spec.kind in ("dist_molefrac", "bott_molefrac", "dist_recovery", "bott_recovery"):
        a = min(max(achieved, 1e-15), 1 - 1e-15)
        # log of the minority quantity: well scaled for high purities
        if v > 0.5:
            return np.log((1 - a) / (1 - v))
        return np.log(a / v)
    return (achieved - v) / max(abs(v), 1e-9)


def _validate_specs(specs, feed: Stream, nc: int):
    if len(specs) != 2:
        raise ColumnError("Exactly two column specifications are required.")
    kinds = [s.kind for s in specs]
    if len(set(kinds)) == 1 and not SPEC_KINDS[kinds[0]][1]:
        raise ColumnError("The two specifications must be different.")
    if {"distillate_rate", "bottoms_rate"} <= set(kinds):
        raise ColumnError("Distillate and bottoms rate are not independent "
                          "(D + B = F). Choose a different pair.")
    for s in specs:
        if s.kind not in SPEC_KINDS:
            raise ColumnError(f"Unknown spec '{s.kind}'")
        if SPEC_KINDS[s.kind][1]:
            if not 0 <= s.component < nc:
                raise ColumnError("Spec component index out of range.")
            if not 0.0 < s.value < 1.0:
                raise ColumnError(f"{s.describe()} must be between 0 and 1.")
        elif s.kind in ("distillate_rate", "bottoms_rate"):
            if not 0.0 < s.value < feed.flow:
                raise ColumnError(f"{s.describe()} must be between 0 and the feed rate.")
        elif s.value <= 0.0:
            raise ColumnError(f"{s.describe()} must be positive.")


def _scan_1d(f, is_D, u0, lo, hi, n=21):
    """Scan f over [lo, hi] (warm-started, ascending), bracket a root, refine with Brent."""
    if is_D:
        p = np.linspace(0.01, 0.99, n)
        grid = np.log(p / (1 - p))
    else:
        grid = np.linspace(max(lo, np.log(0.05)), min(hi, np.log(200.0)), n)
    vals = []
    for g in grid:
        try:
            vals.append(f(g))
        except Exception:  # noqa: BLE001 - a failed point just breaks the bracket
            vals.append(np.nan)
    vals = np.array(vals)
    brackets = [i for i in range(n - 1)
                if np.isfinite(vals[i]) and np.isfinite(vals[i + 1])
                and vals[i] * vals[i + 1] < 0]
    if not brackets:
        k = int(np.nanargmin(np.abs(vals))) if np.any(np.isfinite(vals)) else None
        return (grid[k], vals[k]) if k is not None else (None, None)
    i = min(brackets, key=lambda b: abs(0.5 * (grid[b] + grid[b + 1]) - u0))
    try:
        u = brentq(f, grid[i], grid[i + 1], xtol=1e-12, rtol=1e-12, maxiter=60)
    except (ValueError, RuntimeError):
        return grid[i], vals[i]
    return u, f(u)


def _check_azeotrope(thermo: IdealThermo, cfg: ColumnConfig, feed: Stream, specs,
                     balance=None):
    """Binary product compositions cannot cross an azeotrope from the feed side.

    Checks explicit mole-fraction specs and, when the spec pair fixes the split by
    mass balance (`balance` = (D, d0)), the implied product compositions.
    """
    if thermo.nc != 2 or not hasattr(thermo, "scaled"):
        return
    n0 = thermo.names[0]
    checks = []     # (description, product, x of component 0)
    for s in specs:
        if s.kind in ("dist_molefrac", "bott_molefrac"):
            checks.append((f"{s.describe(thermo.names)} = {s.value:g}",
                           "dist" if s.kind == "dist_molefrac" else "bott",
                           s.value if s.component == 0 else 1.0 - s.value))
    if balance is not None:
        D, d0 = balance
        F = feed.flow
        checks.append((f"These specs imply a distillate with x {n0} = {d0 / D:.4f}, which",
                       "dist", d0 / D))
        checks.append((f"These specs imply a bottoms with x {n0} = "
                       f"{(F * feed.z[0] - d0) / (F - D):.4f}, which", "bott",
                       (F * feed.z[0] - d0) / (F - D)))
    for what, product, target0 in checks:
        P = cfg.p_top if product == "dist" else cfg.pressures()[-1]
        az = thermo.azeotrope(P)
        if az is None:
            continue
        x_az = az[0]
        if (feed.z[0] - x_az) * (target0 - x_az) <= 0:
            raise ColumnError(
                f"{what} lies beyond the azeotrope (x {n0} = {x_az:.4f}, "
                f"T = {az[1] - 273.15:.2f} °C at {P:.4g} kPa). Simple distillation "
                "cannot cross it; choose targets on the feed side.")


_COMP_SPECS = ("dist_molefrac", "bott_molefrac", "dist_recovery", "bott_recovery")


def _mass_balance_D(specs, feed: Stream, nc: int):
    """Binary: two composition/recovery specs fix D by mass balance alone.

    Each spec is linear in (d0, D), with d0 the distillate flow of component 0
    and d1 = D - d0.  Returns (D, d0), or None if the pair does not fix them.
    Raises ColumnError if the pair contradicts the overall balance.
    """
    if nc != 2 or not all(s.kind in _COMP_SPECS for s in specs):
        return None
    F = feed.flow
    f = F * feed.z
    rows, rhs = [], []
    for s in specs:
        i, v = s.component, s.value
        # d_i expressed as (coef_d0, coef_D):  d_0 -> (1, 0),  d_1 -> (-1, 1)
        di = (1.0, 0.0) if i == 0 else (-1.0, 1.0)
        if s.kind == "dist_molefrac":           # d_i - v D = 0
            rows.append((di[0], di[1] - v)); rhs.append(0.0)
        elif s.kind == "bott_molefrac":         # f_i - d_i = v (F - D)
            rows.append((di[0], di[1] - v)); rhs.append(f[i] - v * F)
        elif s.kind == "dist_recovery":         # d_i = v f_i
            rows.append(di); rhs.append(v * f[i])
        else:                                   # d_i = (1 - v) f_i
            rows.append(di); rhs.append((1.0 - v) * f[i])
    A = np.array(rows)
    if abs(np.linalg.det(A)) < 1e-12:
        return None
    d0, D = np.linalg.solve(A, np.array(rhs))
    d1 = D - d0
    tol = 1e-9 * F
    if not (tol < D < F - tol and -tol <= d0 <= f[0] + tol and -tol <= d1 <= f[1] + tol):
        raise ColumnError(
            "These two specifications contradict the overall mass balance "
            f"(they would need D = {D + 0.0:.4g} kmol/h with feed {F:.4g} kmol/h). "
            "Relax one of them.")
    return float(D), float(d0)


def simulate(thermo: IdealThermo, feed: Stream, cfg: ColumnConfig,
             specs: list[Spec], log=lambda m: None) -> ColumnResult:
    cfg.validate()
    _validate_specs(specs, feed, thermo.nc)
    balance = _mass_balance_D(specs, feed, thermo.nc)
    _check_azeotrope(thermo, cfg, feed, specs, balance)
    D_balance = balance[0] if balance is not None else None
    total = cfg.condenser == "total"
    Fq = feed.flow
    messages = []

    R_fixed = D_fixed = None
    free = []
    for s in specs:
        if s.kind == "reflux_ratio":
            R_fixed = s.value
        elif s.kind == "distillate_rate":
            D_fixed = s.value
        elif s.kind == "bottoms_rate":
            D_fixed = Fq - s.value
        else:
            free.append(s)
    if D_balance is not None and D_fixed is None:
        # binary + two composition/recovery specs: D is fixed by mass balance, and
        # with D fixed either spec implies the other. Searching on R alone is far
        # more robust than the 2-D search (which can stall at many stages).
        D_fixed = D_balance
        free = free[:1]

    # initial guesses for the free variables
    R0 = R_fixed if R_fixed is not None else 2.0
    if D_fixed is not None:
        D0 = D_fixed
    elif D_balance is not None:
        D0 = D_balance
    else:
        light = int(np.argmin(thermo.tb))
        D0 = Fq * feed.z[light]
    D0 = min(max(D0, 0.02 * Fq), 0.98 * Fq)

    cache = {"init": None, "solves": 0, "iters": 0}

    def run(R, D):
        sol = solve_RD(thermo, feed, cfg, R, D, init=cache["init"])
        cache["solves"] += 1
        cache["iters"] += sol["iterations"]
        if sol["converged"]:
            cache["init"] = sol
        return sol

    if not free:
        log(f"Solving column at R = {R0:.4g}, D = {D0:.4g} kmol/h")
        sol = run(R0, D0)
    else:
        # unknown vector in transformed space
        var_R = R_fixed is None
        var_D = D_fixed is None

        def unpack(u):
            k = 0
            R, D = R0, D0
            if var_R:
                R = float(np.exp(u[k])); k += 1
            if var_D:
                D = Fq / (1.0 + np.exp(-u[k]))
            return R, D

        u0, lo, hi = [], [], []
        if var_R:
            u0.append(np.log(R0)); lo.append(np.log(1e-3)); hi.append(np.log(1e3))
        if var_D:
            p = D0 / Fq
            u0.append(np.log(p / (1 - p))); lo.append(-12.0); hi.append(12.0)

        def resid(u):
            R, D = unpack(u)
            sol = run(R, D)
            return [_spec_residual(_spec_value(sol, feed, s, total), s) for s in free]

        log("Searching reflux ratio / distillate rate to meet specifications ...")
        ls = least_squares(resid, np.array(u0), bounds=(lo, hi), xtol=1e-12,
                           ftol=1e-12, gtol=1e-12, diff_step=1e-5, max_nfev=100)
        u_best, f_best = ls.x, np.max(np.abs(ls.fun))
        if f_best > 1e-5 and len(u0) == 1:
            # non-monotonic response (e.g. pinched non-ideal column): bracket + Brent
            log("Local search missed; scanning for a bracketing interval ...")
            u_b, f_b = _scan_1d(lambda v: resid([v])[0], var_D, u0[0], lo[0], hi[0])
            if u_b is not None and abs(f_b) < f_best:
                u_best, f_best = np.array([u_b]), abs(f_b)
        R, D = unpack(u_best)
        sol = run(R, D)
        if f_best > 1e-5:
            messages.append("WARNING: specifications could not be met exactly "
                            "(check feasibility: more stages, other specs).")

    log(f"{cache['solves']} column solve(s), {cache['iters']} MESH iterations in total")
    if sol["method"] not in ("Wang-Henke",):
        log(f"Final solve used {sol['method']}")
    if sol["infeasible"]:
        messages.append("WARNING: infeasible column - an internal vapour flow is zero or "
                        "negative (e.g. reflux too low for a vapour feed). Raise the reflux "
                        "ratio or boil-up.")
    elif not sol["converged"]:
        messages.append("WARNING: inner MESH iteration did not fully converge.")

    res = mesh_residual(thermo, feed, cfg, sol)
    if res > 1e-6 and not any("MESH" in m or "infeasible" in m for m in messages):
        messages.append(f"WARNING: MESH residual {res:.1e} is large; solution is not reliable.")
    xD = sol["x"][0] if total else sol["y"][0]
    hD = thermo.hL(sol["T"][0], xD) if total else thermo.hV(sol["T"][0], xD)
    Pd, Pb = sol["P"][0], sol["P"][-1]
    dist = Stream("D", sol["D"], xD.copy(), float(sol["T"][0]), float(Pd),
                  0.0 if total else 1.0, xD.copy() if total else sol["x"][0].copy(),
                  sol["y"][0].copy() if not total else xD.copy(), float(hD))
    xb = sol["x"][-1]
    bott = Stream("B", sol["B"], xb.copy(), float(sol["T"][-1]), float(Pb), 0.0,
                  xb.copy(), sol["y"][-1].copy(), float(thermo.hL(sol["T"][-1], xb)))

    report = []
    for s in specs:
        report.append((s, _spec_value(sol, feed, s, total)))

    return ColumnResult(
        converged=bool(sol["converged"] and res < 1e-6
                       and not any(m.startswith("WARNING") for m in messages)),
        iterations=cache["iters"], R=sol["R"], D=sol["D"], B=sol["B"],
        T=sol["T"], P=sol["P"], x=sol["x"], y=sol["y"], L=sol["L"], V=sol["V"],
        Qc=float(sol["Qc"]), Qr=float(sol["Qr"]), boilup=float(sol["V"][-1] / sol["B"]),
        distillate=dist, bottoms=bott, feed=feed, config=cfg, mesh_residual=res,
        spec_report=report, messages=messages)
