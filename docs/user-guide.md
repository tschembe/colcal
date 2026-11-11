# ChemEngLab user guide

ChemEngLab simulates a single binary distillation column. This guide walks through the
window, each input page, and how to read the results.

## Starting the program

    ./run.sh                                   # first run creates .venv and installs packages
    ./run.sh examples/ethanol_water_nrtl.clab  # open a case directly

The window has four areas:

| Area | Purpose |
|---|---|
| Toolbar | New / Open / Save, **Run** (F5), **Shortcut design** (F6), Reset results, Units |
| Flowsheet (left) | Schematic of the column. Click the feed, column, condenser, reboiler or a product to jump to its page. After a run it shows flows, temperatures, compositions and duties. |
| Pages (right) | Input and result tabs, described below |
| Messages (bottom) | Log of what the solver did, warnings and errors |

The status bar shows whether the current results are converged, stale ("Inputs changed –
rerun") or missing.

## Typical workflow

1. **Components** – pick the two components and the property method.
2. **Feed** – flow, pressure, thermal condition and composition.
3. **Shortcut** (optional) – get a first estimate of stages, feed location and reflux.
4. **Column** – stages, feed stage, condenser type, pressures.
5. **Specifications** – choose two targets.
6. **Run** – inspect Results and Profiles.

## Components page

- **Component list** – two components from the built-in library (14 compounds).
- **Property method**
  - *Ideal* – Raoult's law. Good for similar, non-polar molecules
    (benzene/toluene, hexane/heptane).
  - *NRTL* – activity-coefficient model for non-ideal liquids (alcohols, water,
    ketones). Needed to predict azeotropes.
- **NRTL binary parameters** – shown when NRTL is selected. They load automatically from
  the databank when the pair is known; the label shows *built-in databank*,
  *user-modified* or *none in databank (zeros)*. You can type your own values
  (form: τij = aij + bij/T, T in kelvin) and return with **Reset to databank**.
- **Phase behaviour** – the azeotrope (if any) at the feed pressure and the
  infinite-dilution activity coefficients γ∞. γ∞ far from 1 means a strongly
  non-ideal pair.

Selecting a pair that exists in the databank switches the method to NRTL automatically
(a message tells you). If you pick a polar pair with the ideal model, or NRTL with all
parameters zero, a red warning appears.

Databank pairs: ethanol–water, methanol–water, acetone–water, acetone–methanol.

## Feed page

- **Molar flow**, **pressure**, and either **vapour fraction** or **temperature**.
- **Composition** – type one mole fraction and the other is completed for you.
- **Calculated feed condition** updates as you type: phase, temperature, bubble and dew
  points, molar enthalpy and the thermal condition **q**
  (1 = saturated liquid, 0 = saturated vapour, >1 subcooled, <0 superheated).

## Column page

- **Number of stages** counts the condenser (stage 1) and the reboiler (last stage).
  A 20-stage column has 18 trays.
- **Feed stage** – 2 … N.
- **Condenser** – *total* (liquid distillate) or *partial* (vapour distillate; the
  condenser then counts as an equilibrium stage).
- **Pressure** – condenser pressure and a pressure drop per stage.

Stages are theoretical (100 % efficient).

## Specifications page

With feed, pressure and stage count fixed, the column has two degrees of freedom. Pick
any two different specifications:

| Specification | Notes |
|---|---|
| Reflux ratio | L/D, molar |
| Distillate rate / Bottoms rate | Not both: D + B = F |
| Boil-up ratio | V/B from the reboiler |
| Distillate / Bottoms mole fraction | of a chosen component |
| Recovery in distillate / bottoms | fraction of a component's feed leaving in that product |
| Condenser / Reboiler duty | |

*Reflux ratio + distillate rate* is solved directly and is fastest. Any other pair is met
by searching for the reflux ratio and distillate rate that satisfy it.

The program checks specifications before solving and explains what is wrong when:

- the two specifications contradict the overall mass balance;
- a product composition lies beyond an azeotrope (simple distillation cannot cross it);
- a value is out of range.

If a target is feasible in principle but cannot be reached with the given stages, the run
finishes with the warning *specifications could not be met exactly*; add stages or relax
the target.

## Shortcut page

Fenske–Underwood–Gilliland estimate. Enter the light-key recovery in the distillate, the
heavy-key recovery in the bottoms and R/Rmin (typically 1.1–1.5). **Calculate** shows
minimum stages, minimum reflux, the stage count and feed stage. **Apply to column**
copies the stage count, feed stage, reflux ratio and distillate rate to the rigorous
column so you can press Run.

The shortcut assumes constant relative volatility, so for non-ideal (NRTL) systems treat
it as a rough starting point. It refuses splits that cross an azeotrope.

## Results page

- **Summary** – property method, reflux and boil-up ratios, product rates, condenser and
  reboiler duties, and each specification's target against the achieved value.
- **Streams** – feed, distillate and bottoms: conditions, flows, compositions and
  component recoveries.
- **Stages** – temperature, pressure, liquid and vapour flows and compositions for every
  stage.

The status line reports the **MESH residual**: the largest scaled error in the material,
equilibrium and energy balances. Values below 1e-6 count as converged; typical values are
around 1e-12.

**File → Export results (CSV)** writes all three tables.

## Profiles page

- **Temperature / Composition / Flows** – profiles against stage number, with the feed
  stage marked.
- **McCabe-Thiele** – equilibrium curve, operating lines (constant molar overflow, for
  reference), q-line, and the stages stepped off from the rigorous solution. Stages
  crowding together show a *pinch*: more stages there buy almost no separation.
- **T-x-y** – bubble and dew curves at the top pressure, with the feed point. An
  azeotrope appears where the curves touch.

## Units

Switch between **SI** (°C, kPa, kmol/h, kW) and **Field** (°F, psia, lbmol/h, MMBtu/h) at
any time from the toolbar or the View menu. All inputs and results convert; case files
always store SI values.

## Files

Cases are saved as `.clab` files (JSON). They contain inputs only, not results. Example
cases are in `examples/`.

## Troubleshooting

| Message | Meaning and fix |
|---|---|
| *…lies beyond the azeotrope* | The requested purity is on the far side of the azeotrope. Choose a target on the feed side. |
| *…contradict the overall mass balance* | The two specifications cannot both hold. Relax one. |
| *specifications could not be met exactly* | Not enough stages or reflux for the targets. Add stages, move the feed stage or relax a target. |
| *infeasible column – an internal vapour flow is zero or negative* | Usually a vapour feed with too little reflux. Raise the reflux ratio or boil-up. |
| *Feed mole fractions sum to …* | Press **Normalize** on the Feed page. |
| A run takes several seconds | Normal for non-ideal columns near an azeotrope with purity specifications. |
| Window does not open, error mentions `xcb` | On X11 install `libxcb-cursor0` (`sudo apt install libxcb-cursor0`). On Wayland `run.sh` selects the Wayland backend automatically. |
