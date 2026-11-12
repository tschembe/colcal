"""Unit-of-measure conversion between internal SI values and display units.

Internal (canonical) units:
    temperature K, pressure kPa, molar flow kmol/h, mass flow kg/h,
    duty kW, molar enthalpy kJ/kmol.
"""
from __future__ import annotations

# quantity -> unit set -> (label, to_display(si), to_si(display))
_LIN = lambda f: (lambda v: v * f, lambda v: v / f)

_QTY = {
    "temperature": {
        "SI": ("°C", lambda v: v - 273.15, lambda v: v + 273.15),
        "Field": ("°F", lambda v: (v - 273.15) * 1.8 + 32.0,
                  lambda v: (v - 32.0) / 1.8 + 273.15),
    },
    "pressure": {
        "SI": ("kPa", *_LIN(1.0)),
        "Field": ("psia", *_LIN(0.1450377377)),
    },
    "dpressure": {
        "SI": ("kPa", *_LIN(1.0)),
        "Field": ("psi", *_LIN(0.1450377377)),
    },
    "molarflow": {
        "SI": ("kmol/h", *_LIN(1.0)),
        "Field": ("lbmol/h", *_LIN(2.20462262)),
    },
    "massflow": {
        "SI": ("kg/h", *_LIN(1.0)),
        "Field": ("lb/h", *_LIN(2.20462262)),
    },
    "duty": {
        "SI": ("kW", *_LIN(1.0)),
        "Field": ("MMBtu/h", *_LIN(3412.14163 / 1e6)),
    },
    "enthalpy": {
        "SI": ("kJ/kmol", *_LIN(1.0)),
        "Field": ("Btu/lbmol", *_LIN(0.429922614)),
    },
    "heatcap": {
        "SI": ("kJ/kmol·K", *_LIN(1.0)),
        "Field": ("Btu/lbmol·°F", *_LIN(0.238845897)),
    },
    "htc": {
        "SI": ("W/m²·K", *_LIN(1.0)),
        "Field": ("Btu/h·ft²·°F", *_LIN(0.176110184)),
    },
    "area": {
        "SI": ("m²", *_LIN(1.0)),
        "Field": ("ft²", *_LIN(10.7639104)),
    },
    "dtemp": {
        "SI": ("K", *_LIN(1.0)),
        "Field": ("°F", *_LIN(1.8)),
    },
    "volflow": {
        "SI": ("m³/h", *_LIN(1.0)),
        "Field": ("gpm", *_LIN(4.40286745)),
    },
    "latent": {
        "SI": ("kJ/kg", *_LIN(1.0)),
        "Field": ("Btu/lb", *_LIN(0.429922614)),
    },
    "length": {
        "SI": ("m", *_LIN(1.0)),
        "Field": ("ft", *_LIN(3.2808399)),
    },
    "velocity": {
        "SI": ("m/s", *_LIN(1.0)),
        "Field": ("ft/s", *_LIN(3.2808399)),
    },
    "density": {
        "SI": ("kg/m³", *_LIN(1.0)),
        "Field": ("lb/ft³", *_LIN(0.0624279606)),
    },
    "viscosity": {                       # internal Pa s
        "SI": ("mPa·s", *_LIN(1000.0)),
        "Field": ("cP", *_LIN(1000.0)),
    },
    "surftension": {                     # internal N/m
        "SI": ("mN/m", *_LIN(1000.0)),
        "Field": ("dyn/cm", *_LIN(1000.0)),
    },
    "massflow_s": {                      # internal kg/s (tray loads)
        "SI": ("kg/s", *_LIN(1.0)),
        "Field": ("lb/s", *_LIN(2.20462262)),
    },
    "none": {
        "SI": ("", *_LIN(1.0)),
        "Field": ("", *_LIN(1.0)),
    },
}

UNIT_SETS = ("SI", "Field")


def label(qty: str, uset: str) -> str:
    return _QTY[qty][uset][0]


def to_display(qty: str, uset: str, value: float) -> float:
    return _QTY[qty][uset][1](value)


def to_si(qty: str, uset: str, value: float) -> float:
    return _QTY[qty][uset][2](value)
