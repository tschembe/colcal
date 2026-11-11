"""Material stream (internal SI: kmol/h, K, kPa, kJ/kmol)."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .thermo import IdealThermo


@dataclass
class Stream:
    name: str
    flow: float                 # kmol/h
    z: np.ndarray               # overall mole fractions
    T: float                    # K
    P: float                    # kPa
    vf: float                   # molar vapour fraction
    x: np.ndarray = field(default=None)   # liquid-phase composition
    y: np.ndarray = field(default=None)   # vapour-phase composition
    h: float = 0.0              # molar enthalpy, kJ/kmol

    @property
    def comp_flows(self) -> np.ndarray:
        return self.flow * self.z

    def mass_flow(self, mw: np.ndarray) -> float:
        return float(self.flow * np.dot(self.z, mw))

    @classmethod
    def from_TP(cls, name, thermo: IdealThermo, flow, z, T, P) -> "Stream":
        z = np.asarray(z, dtype=float) / np.sum(z)
        beta, x, y = thermo.flash_TP(z, T, P)
        h = thermo.stream_enthalpy(beta, T, x, y)
        return cls(name, flow, z, float(T), float(P), float(beta), x, y, h)

    @classmethod
    def from_PVF(cls, name, thermo: IdealThermo, flow, z, P, vf) -> "Stream":
        z = np.asarray(z, dtype=float) / np.sum(z)
        T, x, y = thermo.flash_PVF(z, P, vf)
        h = thermo.stream_enthalpy(vf, T, x, y)
        return cls(name, flow, z, float(T), float(P), float(vf), x, y, h)
