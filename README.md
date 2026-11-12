# ColCal – Column Calculator

A desktop chemical-engineering simulator with a classic gray interface. Version 0.3
models one binary distillation column, for teaching and for first-pass design.

![McCabe-Thiele diagram for an ethanol-water column](docs/images/mccabe_thiele.png)

## Features

- **Column design** (Design tab): give the product targets and R/Rmin; the program
  finds the number of stages, the feed stage and the reflux ratio — shortcut estimate
  (FUG), minimum reflux from the equilibrium curve, then the smallest rigorous column that
  meets the targets with the best feed stage.
- **Rigorous column**: equilibrium-stage MESH model with total or partial condenser,
  pressure drop, and any two of ten specifications (reflux ratio, product rates,
  purities, recoveries, duties).
- **Shortcut design**: Fenske–Underwood–Gilliland with one-click transfer to the
  rigorous column.
- **Thermodynamics**: ideal (Raoult) or NRTL, with a small validated parameter databank,
  editable parameters and automatic azeotrope detection.
- **Feasibility checks**: targets beyond an azeotrope or contradicting the mass balance
  are rejected with an explanation before solving.
- **Column sizing**: O'Connell tray efficiency, actual trays, diameter from Fair's
  flooding correlation on every tray, and column height; liquid properties from Perry's
  Handbook.
- **Condenser and reboiler sizing**: Q, LMTD/ΔT, area, cooling-water and steam flows from
  U and the utility conditions.
- **Clear data origin**: inputs in black, calculated values in blue, required empty
  fields in yellow.
- **Results**: stream and stage tables, temperature/composition/flow profiles,
  McCabe–Thiele and T-x-y diagrams, CSV export.
- **Units**: SI or field units, switchable at any time.

## Run

    ./run.sh                                    # first run sets up .venv
    ./run.sh examples/ethanol_water_nrtl.clab   # open a case directly

Requires Python 3.11+ on Linux (developed on Ubuntu, Wayland or X11).

Tests: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q`

## Quick tour

1. On the **Design** tab, check the product targets and press **F7**: the program
   designs the column. **Apply to column** makes it the current case.
2. Or press **F6** for a quick shortcut estimate, **Apply to column**, then **F5**.
3. Open **Profiles → McCabe-Thiele**.
4. On **Components**, choose Ethanol and Water: the method switches to NRTL and the
   azeotrope is shown.

![Components page with NRTL parameters](docs/images/components_nrtl.png)

Condenser and reboiler sizing (black = your input, blue = calculated):

![Exchangers page](docs/images/exchangers.png)

A blank case marks what you still have to enter:

![Required inputs highlighted in yellow](docs/images/required_inputs.png)

## Documentation

- [User guide](docs/user-guide.md) – every page of the program, troubleshooting
- [Models and numerical methods](docs/theory.md) – equations, solver strategy, limitations
- [Developer guide](docs/developer.md) – architecture, scripting the engine, extending it

## Limitations

Binary mixtures, ideal vapour phase, theoretical stages, vapour–liquid equilibrium only
(no liquid–liquid splitting). The NRTL databank covers four pairs; other pairs need
parameters from the literature. See [theory](docs/theory.md#6-limitations).
