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

## 5. Limitations

- Binary mixtures only (the solver core is written for nc components; the GUI and the
  NRTL parameter handling are binary).
- Ideal vapour phase: not suitable at high pressure or for associating vapours.
- Vapour–liquid equilibrium only. Liquid–liquid phase splitting is not detected.
- Theoretical stages; no tray efficiency or hydraulics.
- Constant liquid heat capacity; Antoine constants are extrapolated outside their fitted
  range.
- The shortcut method assumes constant relative volatility.

## References

- J. D. Seader, E. J. Henley, D. K. Roper, *Separation Process Principles* (Wang–Henke,
  Naphtali–Sandholm, FUG).
- H. Renon, J. M. Prausnitz, "Local compositions in thermodynamic excess functions for
  liquid mixtures", *AIChE J.* 14 (1968) 135.
- B. E. Poling, J. M. Prausnitz, J. P. O'Connell, *The Properties of Gases and Liquids*.
- *Perry's Chemical Engineers' Handbook* (VLE data used for validation).
