"""Thermodynamic models.

    IdealThermo : Raoult's law                 y_i P = x_i Psat_i(T)
    NRTLThermo  : modified Raoult's law         y_i P = x_i gamma_i(T, x) Psat_i(T)
                  (ideal vapour, NRTL liquid activity coefficients)

Internal units:  T [K], P [kPa], enthalpy [kJ/kmol].
Enthalpy reference: pure liquid components at 25 degC.

    h_L(T, x) = sum x_i * CpL_i * (T - Tref) + h_E(T, x)
    H_V(T, y) = sum y_i * [CpL_i * (T - Tref) + dHvap_i(T)]
    dHvap_i(T) = dHvap_b,i * ((Tc_i - T)/(Tc_i - Tb_i))**0.38     (Watson)
    h_E = -R T^2 sum x_i d(ln gamma_i)/dT                           (Gibbs-Helmholtz)

All property functions are vectorised: a composition array of shape
(n, nc) with T/P arrays of shape (n,) evaluates n states at once.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import brentq

from . import components as complib

TREF = 298.15
R_GAS = 8.314462618       # kJ/(kmol K)
LN10 = np.log(10.0)
MMHG_TO_KPA = 0.133322368
T_MIN, T_MAX = 120.0, 1000.0


class ThermoError(RuntimeError):
    pass


class IdealThermo:
    name = "Ideal (Raoult + Antoine)"
    key = "ideal"

    def __init__(self, comp_names: list[str]):
        self.comps = [complib.get(n) for n in comp_names]
        self.names = list(comp_names)
        self.nc = len(self.comps)
        a = np.array([c.antoine for c in self.comps], dtype=float)
        self.A, self.B, self.C = a[:, 0], a[:, 1], a[:, 2]
        self.mw = np.array([c.mw for c in self.comps])
        self.tb = np.array([c.tb for c in self.comps])
        self.tc = np.array([c.tc for c in self.comps])
        self.dhb = np.array([c.dhvap_b for c in self.comps])
        self.cpl = np.array([c.cpl for c in self.comps])

    # ------------------------------------------------------------------ Psat
    def ln_psat(self, T):
        """ln(Psat [kPa]); T scalar or (n,) -> (nc,) or (n, nc)."""
        T = np.asarray(T, dtype=float)[..., None]
        return LN10 * (self.A - self.B / (self.C + T - 273.15)) + np.log(MMHG_TO_KPA)

    def psat(self, T):
        return np.exp(self.ln_psat(T))

    def dln_psat_dT(self, T):
        T = np.asarray(T, dtype=float)[..., None]
        return LN10 * self.B / (self.C + T - 273.15) ** 2

    def tsat(self, P):
        """Pure-component saturation temperatures [K] at pressure P [kPa]."""
        lp = np.log(np.asarray(P, dtype=float) / MMHG_TO_KPA) / LN10
        return self.B / (self.A - lp) - self.C + 273.15

    # ------------------------------------------------------ activity model
    def lngamma(self, T, x):
        """ln(activity coefficients); ideal solution -> zeros."""
        return np.zeros(np.broadcast_shapes(np.shape(x), np.shape(T)[:1] + (self.nc,))
                        if np.ndim(T) else np.shape(x))

    def dlngamma_dT(self, T, x):
        return np.zeros_like(np.asarray(x, dtype=float))

    def gamma(self, T, x):
        return np.exp(self.lngamma(T, x))

    def K(self, T, P, x=None):
        """K_i = gamma_i Psat_i / P.  Ideal model ignores x."""
        P = np.asarray(P, dtype=float)[..., None]
        k = self.psat(T) / P
        if x is not None:
            k = k * self.gamma(T, x)
        return k

    # ------------------------------------------------------------ enthalpy
    def dhvap(self, T):
        T = np.asarray(T, dtype=float)[..., None]
        tr = np.clip((self.tc - T) / (self.tc - self.tb), 0.0, None)
        return self.dhb * tr ** 0.38

    def hE(self, T, x):
        """Excess liquid enthalpy, kJ/kmol."""
        return np.zeros(np.shape(np.asarray(x))[:-1])

    def hL(self, T, x):
        T = np.asarray(T, dtype=float)
        x = np.asarray(x, dtype=float)
        return np.sum(x * self.cpl * (T[..., None] - TREF), axis=-1) + self.hE(T, x)

    def hV(self, T, y):
        T = np.asarray(T, dtype=float)
        hi = self.cpl * (T[..., None] - TREF) + self.dhvap(T)
        return np.sum(np.asarray(y) * hi, axis=-1)

    # --------------------------------------------------- bubble / dew points
    def _initial_T(self, z, P):
        return np.clip(np.sum(z * self.tsat(P[:, None] * np.ones(self.nc)), axis=-1),
                       T_MIN, T_MAX)

    def bubble_T(self, x, P, T0=None, tol=1e-10, maxit=100):
        """Bubble temperature(s): solve ln(sum gamma_i Psat_i x_i / P) = 0."""
        x = np.atleast_2d(np.asarray(x, dtype=float))
        P = np.broadcast_to(np.asarray(P, dtype=float), x.shape[:1]).copy()
        T = self._initial_T(x, P) if T0 is None else np.broadcast_to(
            np.asarray(T0, dtype=float), x.shape[:1]).copy()
        f = np.ones(len(T))
        for _ in range(maxit):
            kx = self.K(T, P, x) * x
            s = kx.sum(axis=1)
            f = np.log(s)
            df = np.sum(kx * (self.dln_psat_dT(T) + self.dlngamma_dT(T, x)), axis=1) / s
            step = np.clip(f / df, -40.0, 40.0)
            T = np.clip(T - step, T_MIN, T_MAX)
            if np.all(np.abs(step) < tol * T):
                return T
        if np.all(np.abs(f) < 1e-7):
            return T
        raise ThermoError("Bubble-point calculation did not converge")

    def dew_T(self, y, P, T0=None, tol=1e-10, maxit=200):
        """Dew temperature(s): solve sum y_i / K_i(T, x) = 1, x = (y/K)/sum."""
        y = np.atleast_2d(np.asarray(y, dtype=float))
        P = np.broadcast_to(np.asarray(P, dtype=float), y.shape[:1]).copy()
        T = self._initial_T(y, P) if T0 is None else np.broadcast_to(
            np.asarray(T0, dtype=float), y.shape[:1]).copy()
        x = y.copy()
        f = np.ones(len(T))
        for _ in range(maxit):
            yk = y / self.K(T, P, x)
            s = yk.sum(axis=1)
            x_new = yk / s[:, None]
            f = np.log(s)
            df = -np.sum(yk * (self.dln_psat_dT(T) + self.dlngamma_dT(T, x)), axis=1) / s
            step = np.clip(f / df, -40.0, 40.0)
            T = np.clip(T - step, T_MIN, T_MAX)
            dx = np.max(np.abs(x_new - x))
            x = x_new
            if np.all(np.abs(step) < tol * T) and dx < 1e-12:
                return T
        if np.all(np.abs(f) < 1e-7):
            return T
        raise ThermoError("Dew-point calculation did not converge")

    # ------------------------------------------------------------- flashes
    @staticmethod
    def _rachford_rice(z, K):
        """Return vapour fraction beta in [0, 1] (clipped outside 2-phase)."""
        km1 = K - 1.0
        if np.sum(z * km1) <= 0.0:          # g(0) <= 0  -> subcooled
            return 0.0
        if np.sum(z * km1 / K) >= 0.0:      # g(1) >= 0  -> superheated
            return 1.0
        g = lambda b: np.sum(z * km1 / (1.0 + b * km1))
        return brentq(g, 0.0, 1.0, xtol=1e-14)

    def flash_TP(self, z, T, P):
        """Isothermal flash -> (beta, x, y).  Successive substitution on x."""
        z = np.asarray(z, dtype=float)
        Tb = float(self.bubble_T(z, P)[0])
        Td = float(self.dew_T(z, P)[0])
        if T <= Tb:
            K = self.K(T, P, z)
            return 0.0, z.copy(), K * z / np.sum(K * z)       # incipient vapour
        if T >= Td:
            x = z / self.K(T, P, z)
            x /= x.sum()
            for _ in range(200):                               # incipient liquid
                xn = z / self.K(T, P, x)
                xn /= xn.sum()
                if np.max(np.abs(xn - x)) < 1e-13:
                    break
                x = xn
            return 1.0, x, z.copy()
        x = z.copy()
        beta = 0.5
        for _ in range(500):
            K = self.K(T, P, x)
            beta = self._rachford_rice(z, K)
            xn = z / (1.0 + beta * (K - 1.0))
            xn /= xn.sum()
            if np.max(np.abs(xn - x)) < 1e-13:
                x = xn
                break
            x = xn
        K = self.K(T, P, x)
        y = K * x
        return float(beta), x, y / y.sum()

    def flash_PVF(self, z, P, vf):
        """Flash at given pressure and vapour fraction -> (T, x, y)."""
        z = np.asarray(z, dtype=float)
        if vf <= 0.0:
            Tb = float(self.bubble_T(z, P)[0])
            K = self.K(Tb, P, z)
            return Tb, z.copy(), K * z / np.sum(K * z)
        if vf >= 1.0:
            Td = float(self.dew_T(z, P)[0])
            _, x, y = self.flash_TP(z, Td + 1e-9, P)
            return Td, x, z.copy()
        Tb = float(self.bubble_T(z, P)[0])
        Td = float(self.dew_T(z, P)[0])

        def g(T):
            return self.flash_TP(z, T, P)[0] - vf

        T = brentq(g, Tb + 1e-9, Td - 1e-9, xtol=1e-10)
        _, x, y = self.flash_TP(z, T, P)
        return T, x, y

    def stream_enthalpy(self, beta, T, x, y):
        return (1.0 - beta) * float(self.hL(T, x)) + beta * float(self.hV(T, y))

    def rel_volatility(self, T, x, ref: int):
        """alpha_i = K_i / K_ref at liquid composition x."""
        k = self.K(T, 1.0, x)
        return k / k[..., ref:ref + 1]

    # ------------------------------------------------------------ binaries
    def azeotrope(self, P, n=400):
        """Binary azeotrope at pressure P -> (x1, T) or None."""
        if self.nc != 2:
            return None
        xs = np.linspace(1e-6, 1 - 1e-6, n)
        X = np.column_stack([xs, 1 - xs])
        T = self.bubble_T(X, np.full(n, P))
        a = self.rel_volatility(T, X, 1)[:, 0]
        s = np.sign(a - 1.0)
        idx = np.where(s[:-1] * s[1:] < 0)[0]
        if len(idx) == 0:
            return None
        i = idx[0]

        def f(x1):
            x = np.array([x1, 1 - x1])
            t = self.bubble_T(x, P)[0]
            return self.rel_volatility(t, x, 1)[0] - 1.0

        x1 = brentq(f, xs[i], xs[i + 1], xtol=1e-12)
        return float(x1), float(self.bubble_T(np.array([x1, 1 - x1]), P)[0])


class NRTLThermo(IdealThermo):
    """NRTL liquid activity model (Aspen-style temperature dependence).

        tau_ij = a_ij + b_ij / T          (T in K, tau_ii = 0)
        G_ij   = exp(-alpha_ij tau_ij),   alpha_ij = alpha_ji
        ln g_i = sum_j x_j tau_ji G_ji / sum_k x_k G_ki
               + sum_j x_j G_ij / sum_k x_k G_kj
                 * (tau_ij - sum_m x_m tau_mj G_mj / sum_k x_k G_kj)
    """
    name = "NRTL (modified Raoult)"
    key = "nrtl"

    def __init__(self, comp_names, a, b, alpha):
        super().__init__(comp_names)
        self.a = np.asarray(a, dtype=float)          # (nc, nc), zero diagonal
        self.b = np.asarray(b, dtype=float)
        self.alpha = np.asarray(alpha, dtype=float)  # symmetric

    @classmethod
    def binary(cls, comp_names, a12, a21, b12, b21, alpha12):
        a = np.array([[0.0, a12], [a21, 0.0]])
        b = np.array([[0.0, b12], [b21, 0.0]])
        al = np.array([[0.0, alpha12], [alpha12, 0.0]])
        return cls(comp_names, a, b, al)

    def scaled(self, lam: float) -> "NRTLThermo":
        """Copy with tau scaled by lam (lam=0: ideal, lam=1: this model); used for homotopy."""
        return NRTLThermo(self.names, lam * self.a, lam * self.b, self.alpha)

    def lngamma(self, T, x):
        T = np.asarray(T, dtype=float)
        x = np.asarray(x, dtype=float)
        scalar = x.ndim == 1
        X = np.atleast_2d(x)
        Tn = np.broadcast_to(T, X.shape[:1])
        tau = self.a[None] + self.b[None] / Tn[:, None, None]    # (n, i, j)
        G = np.exp(-self.alpha[None] * tau)
        # S_j = sum_k x_k G_kj ; C_j = sum_k x_k tau_kj G_kj
        S = np.einsum("nk,nkj->nj", X, G)
        C = np.einsum("nk,nkj->nj", X, tau * G)
        term1 = C / S
        term2 = np.einsum("nj,nij->ni", X / S, G * (tau - (C / S)[:, None, :]))
        lg = term1 + term2
        return lg[0] if scalar else lg

    def dlngamma_dT(self, T, x, h=1e-3):
        T = np.asarray(T, dtype=float)
        return (self.lngamma(T + h, x) - self.lngamma(T - h, x)) / (2 * h)

    def hE(self, T, x):
        T = np.asarray(T, dtype=float)
        x = np.asarray(x, dtype=float)
        d = self.dlngamma_dT(T, x)
        return -R_GAS * T ** 2 * np.sum(x * d, axis=-1)


def make_thermo(model: str, comp_names: list[str], nrtl_params: dict | None = None):
    """Factory used by the case/GUI layer."""
    if model == "ideal":
        return IdealThermo(comp_names)
    if model == "nrtl":
        p = nrtl_params or {}
        return NRTLThermo.binary(comp_names, p.get("a12", 0.0), p.get("a21", 0.0),
                                 p.get("b12", 0.0), p.get("b21", 0.0),
                                 p.get("alpha", 0.3))
    raise ValueError(f"Unknown thermodynamic model '{model}'")
