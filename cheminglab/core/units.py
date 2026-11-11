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
