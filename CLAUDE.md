# ColCal – Column Calculator

Desktop chemical-engineering simulator (Python, PySide6). Currently one binary
distillation column: shortcut (FUG) and rigorous (MESH) with ideal or NRTL thermodynamics.
A Design tab finds stages / feed stage / reflux from product targets.

## Commands

    ./run.sh                                             # launch the GUI
    QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q     # all tests (~2 min)
    .venv/bin/python -m pytest -q tests/test_engine.py   # fast engine tests (~5 s)

Always use `.venv/bin/python`; the system Python has no Qt, NumPy or SciPy.
For scripts outside pytest set `PYTHONPATH=.`.

To launch the GUI from a shell without a display session:
`WAYLAND_DISPLAY=wayland-0 XDG_RUNTIME_DIR=/run/user/1000 QT_QPA_PLATFORM=wayland ./run.sh`
(Qt's xcb backend needs `libxcb-cursor0`, which is not installed).
To check the GUI visually without a display, grab screenshots with
`QT_QPA_PLATFORM=offscreen` and `widget.grab().save(...)`.

## Layout

- `cheminglab/core/` – components, thermo (`IdealThermo`, `NRTLThermo`), NRTL databank, liquid properties for sizing (`liquid_props.py`), streams, units
- `cheminglab/unitops/` – `column.py` (rigorous), `shortcut.py` (FUG), `design.py` (column design from targets), `sizing.py` (tray efficiency, diameter, height), `exchangers.py` (condenser/reboiler sizing)
- `cheminglab/gui/` – Qt window, panels, plots, flowsheet, theme
- `cheminglab/case.py` – inputs + `.clab` JSON files
- `docs/` – user guide, theory, developer guide (keep in sync with code changes)

## Rules

- `core/` and `unitops/` must not import Qt.
- Engine values are always SI: K, kPa, kmol/h, kJ/kmol, kW. Unit conversion happens only
  in `gui/` via `UnitManager` / `QuantityEdit`.
- Stage numbering: stage 1 = condenser, stage N = reboiler (0-based in code).
- K-values depend on liquid composition: call `thermo.K(T, P, x)`, never `K(T, P)` in
  solver code.
- Physical data (components, NRTL pairs) must come with a test against a literature value.
- A result counts as converged only when the MESH residual is below `MESH_TOL` and no
  internal vapour flow is non-positive. Tests check mass and energy balance closure, not
  just the convergence flag.
- GUI style: classic gray desktop look defined in `gui/style.py`; no web technologies.
- Colour convention (user requirement): user inputs black, program-calculated values
  blue, required-but-empty fields yellow. Use `QuantityEdit.set_value` /
  `set_calculated` / `required=True`, `calc_label()` and `CALC_COLOR`; never show a
  calculated number in black. New required inputs go into `Case.missing()` and
  `Case.blank()`.
- Inputs may be `None` (empty) in a `Case`; check `case.missing()` before computing.

## Solver map (`unitops/column.py`)

- `simulate()` – outer loop: validates specs, mass-balance and azeotrope pre-checks,
  least squares on (ln R, logit D/F), 1-D bracketing fallback.
- `solve_RD()` – inner solve at fixed R, D. Fallback chain: Wang–Henke → Newton
  (`_mesh_newton`) → NRTL homotopy (`_homotopy`) → continuation in D (`_continue_D`).
  `_level` stops the fallbacks nesting inside themselves.
- `_mesh_eqs()` – the single definition of the MESH residuals.
- `design.py: design_column()` – Design tab; uses only `solve_RD` (one solve per trial)
  and `simulate` for the final result. `min_reflux_binary()` – Rmin from the equilibrium
  curve with tangent-pinch checks.

After any solver change run `tests/test_nrtl.py`; the pinched ethanol–water cases there
are the ones that break first.

## Roadmap

Done: ideal + NRTL binary column, shortcut, GUI, docs, condenser/reboiler sizing,
input/calculated/required colour convention, design tab (phase 1), column sizing
(phase 2: O'Connell, Fair flooding, height; Perry's liquid data).
Next (agreed): phase 3 optimisation (R/Rmin, N, feed stage vs. total annual cost).
Candidates: multicomponent GUI, Murphree tray efficiency, sensitivity studies,
Peng–Robinson, more unit operations and a multi-unit flowsheet.
