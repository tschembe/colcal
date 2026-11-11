# ChemEngLab

A desktop chemical-engineering simulator with a classic gray interface. Version 0.2
models one binary distillation column, for teaching and for first-pass design.

![McCabe-Thiele diagram for an ethanol-water column](docs/images/mccabe_thiele.png)

## Features

- **Rigorous column**: equilibrium-stage MESH model with total or partial condenser,
  pressure drop, and any two of ten specifications (reflux ratio, product rates,
  purities, recoveries, duties).
- **Shortcut design**: Fenske–Underwood–Gilliland with one-click transfer to the
  rigorous column.
- **Thermodynamics**: ideal (Raoult) or NRTL, with a small validated parameter databank,
  editable parameters and automatic azeotrope detection.
- **Feasibility checks**: targets beyond an azeotrope or contradicting the mass balance
  are rejected with an explanation before solving.
- **Results**: stream and stage tables, temperature/composition/flow profiles,
  McCabe–Thiele and T-x-y diagrams, CSV export.
- **Units**: SI or field units, switchable at any time.

## Run

    ./run.sh                                    # first run sets up .venv
    ./run.sh examples/ethanol_water_nrtl.clab   # open a case directly

Requires Python 3.11+ on Linux (developed on Ubuntu, Wayland or X11).

Tests: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q`

## Quick tour

1. Press **F6** for a shortcut design, then **Apply to column**.
2. Press **F5** to solve the column rigorously.
3. Open **Profiles → McCabe-Thiele**.
4. On **Components**, choose Ethanol and Water: the method switches to NRTL and the
   azeotrope is shown.

![Components page with NRTL parameters](docs/images/components_nrtl.png)

## Documentation

- [User guide](docs/user-guide.md) – every page of the program, troubleshooting
- [Models and numerical methods](docs/theory.md) – equations, solver strategy, limitations
- [Developer guide](docs/developer.md) – architecture, scripting the engine, extending it

## Limitations

Binary mixtures, ideal vapour phase, theoretical stages, vapour–liquid equilibrium only
(no liquid–liquid splitting). The NRTL databank covers four pairs; other pairs need
parameters from the literature. See [theory](docs/theory.md#5-limitations).
