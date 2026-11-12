# Models and numerical methods

Internal units throughout: temperature K, pressure kPa, molar flow kmol/h, enthalpy
kJ/kmol, duty kW.

## 1. Pure-component properties

Source file: `cheminglab/core/components.py`.

**Vapour pressure** (Antoine):

    log10(Psat / mmHg) = A − B / (C + T/°C)

**Heat of vaporisation** (Watson, from the value at the normal boiling point Tb):

    ΔHvap(T) = ΔHvap,b · ((Tc − T) / (Tc − Tb))^0.38

**Liquid heat capacity** is constant per component.

## 2. Phase equilibrium

Source file: `cheminglab/core/thermo.py`. The vapour phase is an ideal gas.

    y_i P = x_i γ_i(T, x) Psat_i(T)        K_i = γ_i Psat_i / P

- **Ideal model**: γ_i = 1 (Raoult's law).
- **NRTL model** (binary interaction form used by commercial databanks):

      τ_ij = a_ij + b_ij / T          (T in K, τ_ii = 0)
      G_ij = exp(−α_ij τ_ij)          (α_ij = α_ji)

      ln γ_i = Σ_j x_j τ_ji G_ji / Σ_k x_k G_ki
             + Σ_j [ x_j G_ij / Σ_k x_k G_kj ] · ( τ_ij − Σ_m x_m τ_mj G_mj / Σ_k x_k G_kj )

  With all parameters zero NRTL reduces to Raoult's law.

### Enthalpy

Reference state: pure liquid components at 25 °C.

    h_L(T, x) = Σ x_i CpL_i (T − Tref) + h_E(T, x)
    H_V(T, y) = Σ y_i [ CpL_i (T − Tref) + ΔHvap_i(T) ]
    h_E       = −R T² Σ x_i ∂(ln γ_i)/∂T          (Gibbs–Helmholtz; zero for the ideal model)

### Bubble point, dew point, flash

- **Bubble point**: Newton iteration on ln(Σ K_i x_i) = 0, all stages at once.
- **Dew point**: Newton on ln(Σ y_i / K_i) = 0 with x = (y/K)/Σ updated each step.
- **Isothermal flash**: Rachford–Rice with successive substitution on x.
- **Flash at given vapour fraction**: Brent's method on temperature between the bubble
  and dew points.

### Azeotrope

For a binary, the relative volatility α_12 = K_1/K_2 along the bubble curve is scanned for
a crossing of 1 and refined with Brent's method.

### NRTL databank

Source file: `cheminglab/core/nrtl_data.py`. Each pair is tested against literature data
in `tests/test_nrtl.py`.

| Pair (1 atm) | Model | Literature |
|---|---|---|
| Ethanol–water azeotrope | x = 0.897, 78.17 °C | x ≈ 0.894, 78.15 °C |
| Acetone–methanol azeotrope | x = 0.779, 55.2 °C | x ≈ 0.78–0.80, 55.5 °C |
| Methanol–water, x = 0.10 | y = 0.422, 87.8 °C | y ≈ 0.418, 87.7 °C |
| Methanol–water, acetone–water | no azeotrope | none |

## 3. Shortcut design (FUG)

Source file: `cheminglab/unitops/shortcut.py`.

1. Product compositions from the key recoveries.
2. Relative volatility at the top and bottom compositions (including γ for NRTL);
   geometric mean α.
3. **Fenske** – minimum stages:
   N_min = ln[(d_LK/b_LK)(b_HK/d_HK)] / ln α
4. **Underwood** – root θ of Σ α_i z_i/(α_i − θ) = 1 − q, then
   R_min + 1 = Σ α_i x_D,i/(α_i − θ)
5. **Gilliland** (Molokanov form) – stages N at R = (R/R_min)·R_min.
6. **Kirkbride** – feed location.

Feed condition: q = (H_sat.vap − h_F) / (H_sat.vap − h_sat.liq).

Stage count is converted to column numbering (condenser = stage 1, reboiler = last). A
total condenser adds one stage to the Gilliland count; a partial condenser is already an
equilibrium stage.

If the light key is not more volatile than the heavy key at a product composition, the
split crosses an azeotrope and the calculation is refused.

## 4. Rigorous column (MESH)

Source file: `cheminglab/unitops/column.py`. Stage 1 is the condenser, stage N the
(partial) reboiler; every stage is an equilibrium stage.

For each stage j:

    M  (material)     L_{j−1} x_{i,j−1} + V_{j+1} y_{i,j+1} + F_j z_i − (L_j + U_j) x_{i,j} − V_j y_{i,j} = 0
    E  (equilibrium)  y_{i,j} = K_{i,j} x_{i,j}
    S  (summation)    Σ_i y_{i,j} = 1
    H  (energy)       L_{j−1} h_{j−1} + V_{j+1} H_{j+1} + F_j h_F − (L_j + U_j) h_j − V_j H_j − Q_j = 0

Total condenser: liquid distillate U_1 = D, V_1 = 0. Partial condenser: V_1 = D.
Reflux L_1 = R·D. Duties Q_C and Q_R follow from the condenser and overall energy balances.

### Inner solver: fixed reflux ratio R and distillate rate D

A chain of methods, each used only if the previous one does not converge:

1. **Wang–Henke bubble-point method.** Tridiagonal component balances (Thomas
   algorithm) → normalise x → bubble-point temperatures → vapour flows from the energy
   balances. Fast and reliable for ideal and mildly non-ideal mixtures. It stops when the
   temperature and flow corrections vanish, when the full MESH residual is below 1e-6, or
   when the corrections stop shrinking.
2. **Simultaneous Newton** (Naphtali–Sandholm style). Unknowns per stage: ln x, T and V;
   equations M, S and H with E substituted. The Jacobian is built by finite differences
   with a three-colouring of the stages (each stage couples only to its neighbours), so it
   costs 3·(nc+2) residual evaluations. The linear step uses SVD least squares, which
   tolerates the near-singular Jacobian caused by trace components. Steps are bounded
   (|ΔT| ≤ 5 K, |Δ ln x| ≤ 2, V > 0) with a backtracking line search.
3. **NRTL homotopy.** The interaction parameters are scaled by λ; λ = 0 is the ideal
   mixture (easy), λ = 1 the real one. λ is stepped from 0 to 1 with Newton at each step
   and automatic step halving.
4. **Continuation in D.** Converge at a nearby distillate rate, then march D to the
   target with Newton, halving the step on failure.

Wang–Henke fails for strongly non-ideal columns near an azeotrope because the temperature
profile is almost flat there: it updates compositions through temperature, so tiny
temperature errors become large composition errors.

A solution is reported as converged only if the maximum scaled MESH residual is below
1e-6 and no internal vapour flow is zero or negative. A non-positive vapour flow means the
specification is physically infeasible (for example too little reflux for a vapour feed).

### Outer solver: any two specifications

Specifications other than (R, D) are met by searching over ln R and logit(D/F):

1. **Pre-checks** (instant):
   - for two composition/recovery specifications, the overall mass balance fixes D and the
     component split (a 2×2 linear system); contradictory pairs are rejected and D is
     used as the starting guess;
   - explicit or implied product compositions beyond a binary azeotrope are rejected.
2. **Bounded least squares** (trust-region reflective) on the scaled specification
   residuals. Purity and recovery residuals use the logarithm of the minority fraction, so
   high purities are well scaled. Each evaluation warm-starts the inner solver from the
   last converged profile.
3. **Bracketing fallback** for one unknown: if least squares misses, the variable is
   scanned on a grid, a sign change is bracketed and refined with Brent's method. This
   handles non-monotonic responses, such as distillate purity against D in a column
   limited by a tangent pinch.

### Two composition specifications (binary)

When both specifications are product purities or recoveries, D is fixed by the mass
balance, and with D fixed either specification implies the other. The outer search is
then one-dimensional in R, which is much more robust on long columns than the 2-D search.

## 5. Column design

Source file: `cheminglab/unitops/design.py`. Design is the inverse of simulation: the
product targets and a reflux margin R/Rmin are given; the number of stages N, the feed
stage N_F and the reflux ratio R are calculated. Binary mixtures; the light key LK is the
lower-boiling component.

1. **Mass balance.** The two targets (LK in the distillate, HK in the bottoms, each as
   mole fraction or recovery) are linear in (d_LK, D) and give D, x_D and x_B.
2. **Shortcut estimate** (section 3) for a starting N and the Kirkbride feed fraction.
3. **Minimum reflux from the equilibrium curve** (constant molar overflow). With
   y*(x) the equilibrium curve at the mean column pressure and (x_q, y_q) its
   intersection with the q-line, the rectifying operating line through (x_D, x_D) must
   not cross the curve anywhere between x_q and x_D:

       (L/V)_min = max over x in [x_q, x_D) of (x_D − y*(x)) / (x_D − x)

   A tangent pinch (curve bending towards the diagonal, as for ethanol–water close to
   the azeotrope) is found automatically. The stripping line from (x_B, x_B) to the
   intersection of the rectifying line with the q-line is checked the same way; if it
   crosses the curve, the stripping pinch sets the minimum. R_min = (L/V)_min / (1 −
   (L/V)_min). Unlike Underwood's equation this uses the real (non-ideal) equilibrium
   curve rather than one averaged volatility; it neglects heat effects (constant molar
   overflow), so a long rigorous column typically needs a few per cent more reflux.
4. **Stage count.** At R_des = (R/Rmin)·R_min and the mass-balance D, one inner MESH
   solve per trial N tells whether the targets are met. N is increased geometrically from
   the shortcut estimate until they are, then reduced by bisection.
5. **Feed stage.** At that N the feed stage maximising the separation
   ln[x_D,LK/(1 − x_D,LK)] + ln[x_B,HK/(1 − x_B,HK)] is found by integer ternary search
   (the separation is unimodal in the feed position). The stage count is then reduced
   again by bisection, a stage count being feasible if any feed stage meets the targets.
6. **Final reflux.** The designed column meets the targets at R_des, generally with a
   little to spare. The reflux at which it meets them exactly is found by bisection on
   ln R (warm-started inner solves), and the column is solved once more as an ordinary
   simulation at that R and D for the reported results.

Results: N, N_F, R, R/R_min, D, B, top and bottom temperatures, condenser and reboiler
duties and all profiles; diameter and height follow from section 7. Optimisation of
R/Rmin against cost is planned.

## 6. Condenser and reboiler sizing

Source file: `cheminglab/unitops/exchangers.py`. Both exchangers use Q = U · A · ΔT with
the duty Q from the column solution and a user-supplied overall coefficient U.

**Condenser** (cooling water, counter-current). The process side enters as the overhead
vapour at the stage-2 temperature and leaves at the stage-1 (condenser) temperature.

    ΔT_hot  = T_process,in  − T_water,out
    ΔT_cold = T_process,out − T_water,in
    LMTD    = (ΔT_hot − ΔT_cold) / ln(ΔT_hot / ΔT_cold)
    A       = Q_C / (U · LMTD)
    m_water = Q_C / (cp · (T_water,out − T_water,in)),   cp = 4.18 kJ/kg·K, ρ = 995 kg/m³

If either end difference is not positive there is a temperature cross and no area is
reported.

**Reboiler** (condensing saturated steam against boiling bottoms; both sides isothermal).

    T_steam = T_sat(P_steam)                  Antoine for water, two ranges
    λ       = latent heat at T_steam          Watson, from 40.65 kJ/mol at 100 °C
    ΔT      = T_steam − T_bottoms
    A       = Q_R / (U · ΔT)
    m_steam = Q_R / λ

Steam properties agree with steam tables within 0.5 K and 2.5 % (latent heat) up to
1000 kPa. Guidance flags: minimum approach below 5 K in the condenser; reboiler ΔT below
10 K (large area) or above 50 K (film boiling risk).

Simplifications: constant U, no fouling margin, no subcooling or desuperheating zones, no
condensate subcooling of the steam.

## 7. Column sizing (tray column)

Source files: `cheminglab/unitops/sizing.py`, `cheminglab/core/liquid_props.py`. Works on
any solved column (simulation or applied design).

**Liquid properties.**

| Property | Correlation | Source |
|---|---|---|
| density | ρ = C1 / C2^(1 + (1 − T/C3)^C4) | Perry's 8th ed., Table 2-32 (water: VDI Heat Atlas PPDS fit) |
| viscosity | μ = exp(C1 + C2/T + C3 ln T + C4 T^C5) | Perry's 8th ed., Table 2-313 |
| surface tension | σ = Σ σ_i (1 − T/T_c)^n_i | Mulero & Cachadiña 2012 (ethylbenzene: Jasper 1972) |

Perry's 8th edition does not tabulate surface tension; σ enters only as (σ/20)^0.2, so
10 % error changes the diameter by about 1 %. Every value is tested against independent
handbook data (density within 1 %, viscosity 3 %, surface tension 2 %). Mixtures: ideal
volume additivity, ln μ = Σ x ln μ_i, mole-fraction average σ (overestimates σ of
aqueous–organic mixtures). Vapour: ideal gas.

**Overall tray efficiency** (O'Connell, Lockett's fit):

    E_o = 0.492 (α μ_L)^−0.245

with α the key relative volatility and μ_L the feed liquid viscosity [cP], both at the
mean of top and bottom temperature. Actual trays = ⌈(N − 2) / E_o⌉ (the condenser and
the reboiler are not trays). A known efficiency can be entered instead. The correlation
uses one average α and is unreliable for strongly non-ideal mixtures (a warning is given).

**Diameter.** On every tray, with mass flows L and G of liquid and vapour leaving it:

    F_LV  = (L/G) (ρ_V/ρ_L)^0.5
    C_SB  = 0.0105 + 0.1496 TS^0.755 exp(−1.463 F_LV^0.842)   [m/s, TS in m]
    U_f   = C_SB (σ/20)^0.2 ((ρ_L − ρ_V)/ρ_V)^0.5            (σ in mN/m)
    A_d/A_T = 0.1 for F_LV ≤ 0.1,  0.1 + (F_LV − 0.1)/9 up to 1,  0.2 above
    D     = [4 G / (f U_f π (1 − A_d/A_T) ρ_V)]^0.5

C_SB is the Lygeros & Magoulas (1986) fit of Fair's flooding chart (sieve, valve and
bubble-cap trays; F_LV below 0.01 is taken as 0.01); f is the design fraction of
flooding (default 0.8). The largest diameter in each section is reported; the column
diameter is the larger, rounded up to 0.1 m.

**Height** (tangent to tangent): H = (N_actual − 1) · TS + top space + bottom space.

Warnings: diameter below 0.6 m (packing usually preferred), above 6 m, height/diameter
above 30, F_LV beyond Fair's chart, α·μ outside O'Connell's range, properties used
outside their temperature range.

## 8. Limitations

- Binary mixtures only (the solver core is written for nc components; the GUI and the
  NRTL parameter handling are binary).
- Ideal vapour phase: not suitable at high pressure or for associating vapours.
- Vapour–liquid equilibrium only. Liquid–liquid phase splitting is not detected.
- Tray hydraulics limited to flooding (no weeping, entrainment, downcomer backup or
  pressure-drop calculation); overall efficiency from O'Connell; no packed columns.
- Constant liquid heat capacity; Antoine constants are extrapolated outside their fitted
  range.
- The shortcut method assumes constant relative volatility.
- Design: binary mixtures; R_min assumes constant molar overflow.
- Exchanger sizing is a first estimate (constant U, single zone).

## References

- J. D. Seader, E. J. Henley, D. K. Roper, *Separation Process Principles* (Wang–Henke,
  Naphtali–Sandholm, FUG).
- H. Renon, J. M. Prausnitz, "Local compositions in thermodynamic excess functions for
  liquid mixtures", *AIChE J.* 14 (1968) 135.
- B. E. Poling, J. M. Prausnitz, J. P. O'Connell, *The Properties of Gases and Liquids*.
- *Perry's Chemical Engineers' Handbook*, 8th ed. (Tables 2-32 and 2-313; VLE data used
  for validation).
- A. Mulero, I. Cachadiña, M. I. Parra, "Recommended correlations for the surface tension
  of common fluids", *J. Phys. Chem. Ref. Data* 41 (2012) 043105.
- J. J. Jasper, "The surface tension of pure liquid compounds", *J. Phys. Chem. Ref.
  Data* 1 (1972) 841.
- VDI Heat Atlas, 2nd ed., section D3.1 (PPDS liquid density of water).
- J. R. Fair, *Petro/Chem Engineer* 33(10) (1961) 45 (flooding chart);
  A. I. Lygeros, K. G. Magoulas, *Hydrocarbon Processing* 65(12) (1986) 43 (curve fit).
- H. E. O'Connell, *Trans. AIChE* 42 (1946) 741; M. J. Lockett, *Distillation Tray
  Fundamentals* (1986) (curve fit).
