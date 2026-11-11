# Developer guide

## Setup

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    .venv/bin/python main.py

Tests (about one minute; no display needed):

    QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q

Python 3.11+ is required. Dependencies: PySide6, NumPy, SciPy, Matplotlib, pytest.

## Architecture

    main.py                    entry point
    cheminglab/
      case.py                  Case: all user inputs, .clab (JSON) load/save, builds thermo + feed
      core/
        components.py          pure-component library (frozen dataclasses)
        thermo.py              IdealThermo, NRTLThermo, make_thermo()
        nrtl_data.py           NRTL binary parameter databank
        stream.py              Stream: flow, T, P, composition, phase split, enthalpy
        units.py               SI <-> display unit conversion
      unitops/
        column.py              rigorous column: solve_RD() (inner), simulate() (outer)
        shortcut.py            Fenske-Underwood-Gilliland
      gui/
        main_window.py         window, menus, file handling, solver thread
        panels.py              input pages (Components, Feed, Column, Specs, Shortcut)
        results.py             result tables + CSV export
        plots.py               matplotlib profiles, McCabe-Thiele, T-x-y
        flowsheet.py           clickable column schematic (QGraphicsScene)
        widgets.py             UnitManager, QuantityEdit
        style.py               gray theme
    tests/                     test_engine.py, test_nrtl.py, test_gui.py
    docs/                      user guide, theory, this file
    examples/                  sample .clab cases

Rules that keep the layers separate:

- `core/` and `unitops/` never import Qt. Everything there can be used from a script.
- All engine values are SI (K, kPa, kmol/h, kJ/kmol, kW). Conversion happens only in
  `gui/` through `UnitManager`.
- The GUI never computes engineering results itself; it calls `Case`, `simulate` and
  `shortcut`.

## Using the engine from a script

```python
from cheminglab.case import Case
from cheminglab.unitops.column import ColumnConfig, Spec, simulate

case = Case()
case.components = ["Ethanol", "Water"]
case.thermo_model = "nrtl"
case.reset_nrtl()                 # load databank parameters
case.feed.z = [0.1, 0.9]

thermo = case.thermo()
feed = case.feed_stream(thermo)
res = simulate(thermo, feed, ColumnConfig(n_stages=30, feed_stage=20),
               [Spec("dist_molefrac", 0.80, 0), Spec("bott_molefrac", 0.001, 0)])
print(res.converged, res.R, res.D, res.Qr, res.mesh_residual)
```

`simulate` returns a `ColumnResult` with stage profiles (`T`, `P`, `x`, `y`, `L`, `V`),
product `Stream`s, duties and messages. It raises `ColumnError` for invalid or infeasible
input.

## Thermo interface

Any model passed to the solvers must provide (vectorised over stages):

| Method | Meaning |
|---|---|
| `K(T, P, x=None)` | K-values; `x` is the liquid composition |
| `lngamma(T, x)`, `dlngamma_dT(T, x)` | activity model |
| `hL(T, x)`, `hV(T, y)` | molar enthalpies |
| `bubble_T(x, P, T0=None)`, `dew_T(y, P, T0=None)` | saturation temperatures |
| `flash_TP`, `flash_PVF` | feed flashes |
| `tsat(P)`, `tb`, `mw`, `names`, `nc` | pure-component data |
| `scaled(lam)` (optional) | same model with interactions scaled by `lam`; enables the homotopy fallback |

To add a model, subclass `IdealThermo`, override `lngamma` (and `dlngamma_dT`, `hE` if
they are not zero), and register it in `make_thermo`.

## Common extensions

**Add a component** – append a `Component(...)` to `_LIB` in `core/components.py`
(Antoine constants in mmHg/°C). Add a boiling-point check if the data source is new.

**Add an NRTL pair** – add a row to `_DATA` in `core/nrtl_data.py` as
`(a_ij, a_ji, b_ij, b_ji, alpha)` and add a literature check to `tests/test_nrtl.py`
(azeotrope or a VLE point). Do not add parameters without a check.

**Add a column specification** – add it to `SPEC_KINDS`, `_spec_value` and, if needed,
`_spec_residual` and `_validate_specs` in `unitops/column.py`. The GUI picks it up from
`SPEC_KINDS`.

**Add a unit of measure** – add a quantity to `_QTY` in `core/units.py`.

## Solver notes

Read `docs/theory.md` first. Practical points when changing `unitops/column.py`:

- `solve_RD` is the inner solve at fixed (R, D). Its fallback chain is Wang–Henke →
  Newton → NRTL homotopy → continuation in D. The `_level` argument prevents the
  fallbacks from nesting inside themselves (0 = top, 1 = inside continuation,
  2 = inside homotopy).
- `_mesh_eqs` is the single definition of the MESH residuals; Wang–Henke acceptance,
  Newton and the reported residual all use it or mirror it. Change the equations there.
- `MESH_TOL` (1e-6) is the acceptance tolerance. Newton still iterates to 1e-11.
- `_mesh_newton(..., verbose=True)` prints the residual history.
- The hard cases are non-ideal columns near an azeotrope where the bottoms becomes almost
  pure. `tests/test_nrtl.py::test_pinched_columns_converge` covers them; run it after any
  solver change.

## Tests

| File | Covers |
|---|---|
| `tests/test_engine.py` | ideal thermo, flashes, shortcut, every spec type, balances, invalid input, case files |
| `tests/test_nrtl.py` | NRTL consistency, literature VLE and azeotropes, pinched columns, infeasible specs |
| `tests/test_gui.py` | headless GUI workflow: run, component change, units, NRTL controls |

Every result test checks the mass and energy balance closure, not only the solver's own
convergence flag.

## Case file format (`.clab`, version 2)

JSON with keys `version`, `title`, `units`, `components`, `thermo` (`"ideal"`/`"nrtl"`),
`nrtl` (`a12`, `a21`, `b12`, `b21`, `alpha`), `feed`, `column`, `specs`, `shortcut`.
Values are SI. Version 1 files (no `nrtl` key) still load.
