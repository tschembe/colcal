"""Built-in NRTL binary interaction parameters (VLE).

Form:  tau_ij = a_ij + b_ij / T  (T in K),   G_ij = exp(-alpha * tau_ij)

Values are of the type found in commercial VLE databanks (regressed from
DECHEMA VLE data at about 1 atm). Each pair is checked against literature
azeotrope / VLE points in tests/test_nrtl.py. Pairs not listed default to
zero parameters, which makes NRTL identical to Raoult's law.
"""
from __future__ import annotations

# (comp_i, comp_j): (a_ij, a_ji, b_ij, b_ji, alpha)
_DATA = {
    ("Ethanol", "Water"): (-0.8009, 3.4578, 246.18, -586.0809, 0.3),
    ("Methanol", "Water"): (-0.693, 2.7322, 172.9871, -617.2687, 0.3),
    ("Acetone", "Water"): (6.3981, 0.0544, -1808.991, 419.9716, 0.3),
    ("Acetone", "Methanol"): (0.0, 0.0, 101.8859, 114.1347, 0.3),
}


def lookup(c1: str, c2: str) -> dict | None:
    """Parameters for the ordered pair (c1, c2) as a12/a21/b12/b21/alpha, or None."""
    if (c1, c2) in _DATA:
        a12, a21, b12, b21, al = _DATA[(c1, c2)]
    elif (c2, c1) in _DATA:
        a21, a12, b21, b12, al = _DATA[(c2, c1)]
    else:
        return None
    return {"a12": a12, "a21": a21, "b12": b12, "b21": b21, "alpha": al}


def zero() -> dict:
    return {"a12": 0.0, "a21": 0.0, "b12": 0.0, "b21": 0.0, "alpha": 0.3}


def pairs() -> list[tuple[str, str]]:
    return list(_DATA)
