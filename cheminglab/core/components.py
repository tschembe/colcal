"""Pure-component property library.

Antoine equation form:  log10(Psat [mmHg]) = A - B / (C + T [degC])
Heat of vaporisation is given at the normal boiling point and extrapolated
with the Watson correlation.  Liquid heat capacity is taken as constant.

Data: common textbook values (Reid/Prausnitz/Poling; Perry's; Yaws).
"""
from __future__ import annotations

from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class Component:
    name: str
    formula: str
    mw: float          # kg/kmol
    tb: float          # normal boiling point, K
    tc: float          # critical temperature, K
    pc: float          # critical pressure, kPa
    dhvap_b: float     # heat of vaporisation at tb, kJ/kmol
    cpl: float         # liquid heat capacity, kJ/(kmol K)
    antoine: tuple     # (A, B, C) mmHg / degC
    t_range: tuple     # Antoine validity range, degC (informational)
    polar: bool = False  # strongly non-ideal in mixtures (ideal model warns)

    def to_dict(self) -> dict:
        return asdict(self)


_LIB = [
    Component("n-Butane", "C4H10", 58.12, 272.65, 425.1, 3796, 22440, 140.9,
              (6.80896, 935.86, 238.73), (-77, 19)),
    Component("n-Pentane", "C5H12", 72.15, 309.22, 469.7, 3370, 25790, 167.2,
              (6.87632, 1075.78, 233.205), (-50, 58)),
    Component("n-Hexane", "C6H14", 86.18, 341.88, 507.6, 3025, 28850, 195.6,
              (6.87601, 1171.17, 224.408), (-25, 92)),
    Component("n-Heptane", "C7H16", 100.20, 371.58, 540.2, 2740, 31770, 224.7,
              (6.89385, 1264.37, 216.636), (-2, 124)),
    Component("n-Octane", "C8H18", 114.23, 398.83, 568.7, 2490, 34410, 254.6,
              (6.90940, 1349.82, 209.385), (19, 152)),
    Component("Cyclohexane", "C6H12", 84.16, 353.87, 553.6, 4075, 29970, 156.0,
              (6.84130, 1201.53, 222.65), (20, 81)),
    Component("Benzene", "C6H6", 78.11, 353.24, 562.2, 4898, 30720, 136.0,
              (6.90565, 1211.033, 220.790), (8, 103)),
    Component("Toluene", "C7H8", 92.14, 383.79, 591.8, 4108, 33180, 157.3,
              (6.95464, 1344.80, 219.482), (6, 137)),
    Component("Ethylbenzene", "C8H10", 106.17, 409.36, 617.2, 3609, 35570, 185.6,
              (6.95719, 1424.255, 213.206), (26, 164)),
    Component("p-Xylene", "C8H10", 106.17, 411.53, 616.2, 3511, 35670, 182.0,
              (6.99052, 1453.430, 215.307), (27, 166)),
    Component("Acetone", "C3H6O", 58.08, 329.22, 508.1, 4700, 29100, 125.5,
              (7.11714, 1210.595, 229.664), (-13, 55), polar=True),
    Component("Methanol", "CH4O", 32.04, 337.85, 512.6, 8097, 35210, 81.1,
              (8.08097, 1582.271, 239.726), (15, 84), polar=True),
    Component("Ethanol", "C2H6O", 46.07, 351.44, 513.9, 6148, 38560, 112.3,
              (8.20417, 1642.89, 230.300), (-57, 80), polar=True),
    Component("Water", "H2O", 18.015, 373.15, 647.1, 22064, 40650, 75.3,
              (8.07131, 1730.63, 233.426), (1, 100), polar=True),
]

LIBRARY: dict[str, Component] = {c.name: c for c in _LIB}


def get(name: str) -> Component:
    try:
        return LIBRARY[name]
    except KeyError as exc:
        raise KeyError(f"Unknown component '{name}'") from exc


def names() -> list[str]:
    return list(LIBRARY.keys())
