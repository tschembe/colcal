# ColCal user guide

ColCal (Column Calculator) simulates a single binary distillation column. This guide walks through the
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

## Reading the colours

Every number shows where it comes from. The legend is in the status bar.

| Appearance | Meaning |
|---|---|
| **Black** on white | Entered by you (or a default you can change) |
| **Blue** on gray, read-only | Calculated by the program |
| **Yellow** field | Required input that is still empty |
| Pink field | Not a valid number |
| Gray text (Components property table) | Built-in databank value |

Tabs follow the same idea: a **red** label with `*` means the page still needs input,
**blue** labels (Results, Profiles) are calculated pages. On the flowsheet, feed data are
black and results are blue.

**File → New** starts a blank case with all required fields yellow. **Run** refuses to
start while anything required is missing and lists what is needed. **File → New from
example** loads the benzene/toluene example (also shown at start-up).

## Typical workflow

1. **Components** – pick the two components and the property method.
2. **Feed** – flow, pressure, thermal condition and composition.
3. **Shortcut** or **Design** (optional) – let the program find the stages, feed
   location and reflux from your product targets, then *Apply to column*.
4. **Column** – stages, feed stage, condenser type, pressures.
5. **Specifications** – choose two targets.
6. **Run** – inspect Results and Profiles.
7. **Exchangers** – size the condenser and reboiler.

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
  The one you do not specify is calculated and shown in blue in its own field.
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

## Design page

Determines the column from the product targets: you give what the products must be,
the program finds the number of stages, the feed stage and the reflux ratio. Uses the
feed (Feed page) and the condenser type and pressures (Column page); the stage count,
feed stage and specifications are not needed.

**Product targets**

- *Light key in distillate*: mole fraction or recovery of the more volatile component in
  the distillate.
- *Heavy key in bottoms*: mole fraction or recovery of the less volatile component in the
  bottoms.
- *R / Rmin*: reflux margin above the minimum reflux (typically 1.1–1.5).

The line *Mass balance* (blue) shows the distillate rate and product compositions the
targets imply, before anything is solved. Contradictory targets are reported there in red.

**Design column** (button or **F7**) runs the design:

1. the targets fix D and the product compositions by mass balance;
2. shortcut estimate (FUG) for a starting stage count and feed location;
3. minimum reflux from the equilibrium curve; design reflux R = (R/Rmin)·Rmin;
4. the smallest number of stages whose rigorous solution meets the targets at that R,
   with the feed on the stage giving the best separation;
5. the final reflux at which this column meets the targets exactly (at most the design
   R, because the stage count is a whole number).

The table compares the shortcut estimate with the rigorous design. For ideal mixtures the
two agree closely; for non-ideal mixtures (e.g. ethanol–water) the shortcut can be far
off and the rigorous design is the one to use. The search is reported step by step in the
message log. A typical design takes 1–20 s.

The design does not change your case until you press **Apply to column**: this copies the
stage count and feed stage to the Column page and the two targets to the Specifications
page, and shows the design's rigorous solution on Results, Profiles and Exchangers. From
there the column is an ordinary simulation case (F5 reproduces it; change anything and
re-run).

If the targets cannot be reached with 200 stages at the design reflux, the design stops
with a message: raise R/Rmin or relax the targets. Targets beyond an azeotrope are
rejected before any calculation.

## Shortcut page

Fenske–Underwood–Gilliland estimate. Enter the light-key recovery in the distillate, the
heavy-key recovery in the bottoms and R/Rmin (typically 1.1–1.5). **Calculate** shows
minimum stages, minimum reflux, the stage count and feed stage. **Apply to column**
copies the stage count, feed stage, reflux ratio and distillate rate to the rigorous
column so you can press Run.

The shortcut assumes constant relative volatility, so for non-ideal (NRTL) systems treat
it as a rough starting point. It refuses splits that cross an azeotrope.

## Exchangers page

Sizes the condenser and reboiler from the solved column using Q = U · A · ΔT. It needs a
column solution; after that it recalculates instantly when you change a utility input
(no re-run needed). Clicking the condenser or reboiler on the flowsheet opens this page.

**Condenser (cooling water)**

| Inputs | Calculated |
|---|---|
| Cooling water inlet and outlet temperature | Duty Q |
| Overall coefficient U | Process inlet and outlet temperatures |
| | ΔT at the hot and cold ends, log-mean ΔT (LMTD) |
| | Area A |
| | Cooling water mass and volume flow |

**Reboiler (saturated steam)**

| Inputs | Calculated |
|---|---|
| Steam pressure (absolute) | Duty Q |
| Overall coefficient U | Steam saturation temperature and latent heat |
| | Bottoms temperature, ΔT |
| | Area A |
| | Steam mass flow |

Warnings appear when the cooling water is not colder than the process side
(temperature cross), when the approach is below 5 K, when the steam is not hotter than the
bottoms, or when the reboiler ΔT is outside the usual 10–50 K range. Areas and utility
flows also appear in the Results summary and on the flowsheet.

Typical U values: condensers 500–1000 W/m²·K, steam-heated reboilers 800–1500 W/m²·K.

## Sizing page

Sizes the tray column for the current result (run the column, or apply a design). Like
the Exchangers page it updates as soon as an input changes, without re-running the
column.

**Inputs** (black): tray spacing (default 0.6 m), fraction of flooding (0.8), space above
the top tray (1.2 m) and below the bottom tray (2.0 m, liquid sump), and the overall tray
efficiency: *O'Connell (calculated)* shows the correlation value in blue; *User value*
lets you enter a known efficiency (it starts from the O'Connell value).

**Column size** (blue): key relative volatility and feed viscosity used by O'Connell,
theoretical and actual trays, the diameter required in the rectifying and stripping
sections, the column diameter (rounded up to 0.1 m) and the height.

**Tray loading** lists, for every tray, the vapour and liquid loads, densities, surface
tension, flow parameter F_LV, flooding velocity and the required diameter; the largest one
sets the column diameter.

Warnings appear in red, for example for a column below 0.6 m diameter (packing is usually
the better choice) or for a non-ideal mixture where O'Connell is unreliable (enter a
measured efficiency). Diameter and height also appear in the Results summary, on the
flowsheet and in the Design table.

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
any time from the toolbar or the View menu. Exchanger quantities convert too
(Btu/h·ft²·°F, ft², gpm, Btu/lb). All inputs and results convert; case files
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
| *Required input is missing* | Fill the yellow fields on the pages marked with a red `*`. |
| *Temperature cross* (Exchangers) | Cooling water is too warm for the condenser temperature. Lower the water temperatures or raise the column pressure. |
| A run takes several seconds | Normal for non-ideal columns near an azeotrope with purity specifications. |
| Window does not open, error mentions `xcb` | On X11 install `libxcb-cursor0` (`sudo apt install libxcb-cursor0`). On Wayland `run.sh` selects the Wayland backend automatically. |
