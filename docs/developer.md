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
        liquid_props.py        liquid density / viscosity / surface tension (Perry's, Mulero)
        thermo.py              IdealThermo, NRTLThermo, make_thermo()
        nrtl_data.py           NRTL binary parameter databank
        stream.py              Stream: flow, T, P, composition, phase split, enthalpy
        units.py               SI <-> display unit conversion
      unitops/
        column.py              rigorous column: solve_RD() (inner), simulate() (outer)
        exchangers.py          condenser / reboiler sizing, steam properties
        sizing.py              tray column: O'Connell efficiency, Fair flooding diameter, height
        shortcut.py            Fenske-Underwood-Gilliland
        design.py              column design: targets -> N, feed stage, R (design_column)
      gui/
        main_window.py         window, menus, file handling, solver thread
        panels.py              input pages (Components, Feed, Column, Specs, Shortcut)
        exchangers.py          Exchangers page (utility inputs, sizing results)
        design.py              Design tab (product targets, designed column)
        sizing.py              Sizing tab (tray inputs, column size, tray loading)
        results.py             result tables + CSV export
        plots.py               matplotlib profiles, McCabe-Thiele, T-x-y
        flowsheet.py           clickable column schematic (QGraphicsScene)
        widgets.py             UnitManager, QuantityEdit (input / calculated / missing states)
        style.py               gray theme
    tests/                     test_engine.py, test_nrtl.py, test_design.py, test_exchangers.py,
                               test_properties.py, test_sizing.py, test_gui.py
    docs/                      user guide, theory, this file
    examples/                  sample .clab cases

Rules that keep the layers separate:

- `core/` and `unitops/` never import Qt. Everything there can be used from a script.
- All engine values are SI (K, kPa, kmol/h, kJ/kmol, kW). Conversion happens only in
  `gui/` through `UnitManager`.
- The GUI never computes engineering results itself; it calls `Case`, `simulate`,
  `design_column` and `shortcut`.
- Simulation and design are separate engine entry points: `simulate(thermo, feed, cfg,
  specs)` for a given column, `design_column(thermo, feed, targets, condenser, p_top,
  dp_stage)` to determine the column. In the GUI, design is a tab (F7); its result only
  enters the case through *Apply to column*.

## Input / calculated / required convention

The GUI shows the origin of every number: black = user input, blue = calculated,
yellow = required and empty. Keep to it when adding widgets:

- Numeric fields are `QuantityEdit`. Use `set_value(v)` for a user input and
  `set_calculated(v)` for a program result (blue, read-only). Pass `required=True` for
  inputs the calculation cannot run without; an empty required field turns yellow.
- Values may be `None` (empty). `Case.missing()` lists required inputs that are still
  empty, as `(page, description)` pairs; `Case.blank()` creates a case with all of them
  empty. Add new required inputs to both.
- Use `calc_label()` for calculated text and `CALC_COLOR` for calculated table cells.
- A field that is an input in one mode and a result in another (feed temperature /
  vapour fraction) switches between `set_value` and `set_calculated`.

Inputs are sized to their content and never stretched to the window width:
`QuantityEdit` and spin boxes use the shared `FIELD_WIDTH`; wrap combo boxes and spin
boxes in `compact()` (otherwise `QFormLayout` stretches them across the row). Editable
tables use fixed-width value columns and are sized to their contents (see
`FeedPanel._fit_table`).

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
Also add its liquid properties to `_DATA` in `core/liquid_props.py` (Perry's Tables 2-32
and 2-313, Mulero surface tension) and reference values to `tests/test_properties.py`;
`test_every_component_has_sizing_data` fails until you do.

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
| `tests/test_exchangers.py` | steam properties against steam tables, sizing hand calculations, warnings, blank case |
| `tests/test_design.py` | minimum reflux (Underwood formula, ethanol–water tangent pinch), designs meet targets with closed balances and are minimal, bad targets, design inputs in case files |
| `tests/test_properties.py` | liquid density, viscosity, surface tension of every component against handbook values |
| `tests/test_sizing.py` | Fair chart points, O'Connell, hand calculation of a tray, √throughput scaling, inputs, warnings |
| `tests/test_gui.py` | headless GUI workflow: run, component change, units, NRTL controls, input/calculated states, exchangers page |

Every result test checks the mass and energy balance closure, not only the solver's own
convergence flag.

## Case file format (`.clab`, version 4)

JSON with keys `version`, `title`, `units`, `components`, `thermo` (`"ideal"`/`"nrtl"`),
`nrtl` (`a12`, `a21`, `b12`, `b21`, `alpha`), `feed`, `column`, `specs`, `shortcut`,
`condenser_utility` (`cw_in`, `cw_out`, `U`), `reboiler_utility` (`steam_P`, `U`),
`design` (`top_kind`, `top_value`, `bott_kind`, `bott_value`, `r_factor`) and `sizing`
(`tray_spacing`, `flood_fraction`, `top_space`, `bottom_space`, `efficiency`; `null` =
O'Connell).
Values are SI; a required input that is still empty is stored as `null`. Older files
(version 1 without `nrtl`, version 2 without utilities, version 3 without design targets or sizing)
still load.
