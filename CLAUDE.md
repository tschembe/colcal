# ChemEngLab

Desktop chemical-engineering simulator (Python, PySide6). Currently one binary
distillation column: shortcut (FUG) and rigorous (MESH) with ideal or NRTL thermodynamics.

## Commands

    ./run.sh                                             # launch the GUI
    QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q     # all tests (~1 min)
    .venv/bin/python -m pytest -q tests/test_engine.py   # fast engine tests (~5 s)

Always use `.venv/bin/python`; the system Python has no Qt, NumPy or SciPy.
For scripts outside pytest set `PYTHONPATH=.`.

To launch the GUI from a shell without a display session:
`WAYLAND_DISPLAY=wayland-0 XDG_RUNTIME_DIR=/run/user/1000 QT_QPA_PLATFORM=wayland ./run.sh`
(Qt's xcb backend needs `libxcb-cursor0`, which is not installed).
To check the GUI visually without a display, grab screenshots with
`QT_QPA_PLATFORM=offscreen` and `widget.grab().save(...)`.

## Layout

- `cheminglab/core/` – components, thermo (`IdealThermo`, `NRTLThermo`), NRTL databank, streams, units
- `cheminglab/unitops/` – `column.py` (rigorous), `shortcut.py` (FUG)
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

## Solver map (`unitops/column.py`)

- `simulate()` – outer loop: validates specs, mass-balance and azeotrope pre-checks,
  least squares on (ln R, logit D/F), 1-D bracketing fallback.
- `solve_RD()` – inner solve at fixed R, D. Fallback chain: Wang–Henke → Newton
  (`_mesh_newton`) → NRTL homotopy (`_homotopy`) → continuation in D (`_continue_D`).
  `_level` stops the fallbacks nesting inside themselves.
- `_mesh_eqs()` – the single definition of the MESH residuals.

After any solver change run `tests/test_nrtl.py`; the pinched ethanol–water cases there
are the ones that break first.

## Roadmap

Done: ideal + NRTL binary column, shortcut, GUI, docs.
Candidates: multicomponent GUI, Murphree tray efficiency, sensitivity studies,
Peng–Robinson, more unit operations and a multi-unit flowsheet.
