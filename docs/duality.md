# Layer 2: duality and sensitivity analysis

**Updated for the Houston dock change (2026-11-07).** Every site can now unload at least one full truck a day, which raised Houston from 563 to 1,000 cases. The base optimum fell by 107.84 CU, Houston's dock price (2.68 CU on day 21) disappeared, and one price fewer is checked by re-solving. All numbers below are from the new run.

Analysis of the validated Layer 1 base LP (`lp_formulation.md`). Every number comes from a solver run. Tables are in `results/duality/summary.md`, and the Excel version is in the Duality, Sensitivity and Envelope sheets of the workbook.

## Main findings

- **Strong duality holds.** A separately derived and solved dual LP gives 534,614.3314 CU, the same as the primal.
- **Plants aren't the real bottleneck.** Capacity is priced only on days 18–19, and those prices vanish when the ending-stock rule is removed.
- **Demand and transport drive cost.** A 10% change in demand moves cost by −8.7% to +11.4%, and in transport by about ±4.2%. Capacity moves it by under 0.4%.
- **The fill-rate target and shortage penalty don't matter at current values.** They start to matter only when penalties fall below about half their value.
- **Local results have narrow limits here.** Up from its base value, P2's day 19 capacity price holds for only about 0.08 line hours.

## 1. The primal, arranged for dualizing

Each constraint has a dual variable written beside it. Balance rows read "supply − use = requirement", so a positive dual means one more case is valuable there.

| Row | Equation | Dual | Sign |
|---|---|---|---|
| Plant balance | `x_pft + I_p,f,t−1 − Σ_out(p) y_aft − I_pft = −I⁰_pf·[t=1]` | `λ_pft` | Free |
| DC balance | `Σ_in(d) y_a,f,t−L_a + I_d,f,t−1 − Σ_out(d) y_aft − I_dft = −I⁰_df·[t=1]` | `λ_dft` | Free |
| Market balance | `Σ_in(m) y_a,f,t−L_a + I_m,f,t−1 + u_mft − I_mft = D_mft − I⁰_mf·[t=1]` | `λ_mft` | Free |
| Lost-sales limit | `u_mft ≤ D_mft` | `ξ_mft` | ≥ 0 |
| Capacity | `Σ_f a_pf x_pft − o_pt ≤ H_p` | `μ_pt` | ≥ 0 |
| Overtime cap | `o_pt ≤ Ō_p` | `ψ_pt` | ≥ 0 |
| Storage | `Σ_f I_nft ≤ S̄_n` | `ν_nt` | ≥ 0 |
| Dock | `Σ_f Σ_in(n) y_a,f,t−L_a ≤ B̄_n` | `δ_nt` | ≥ 0 |
| Fill rate | `Σ_f,t u_mft ≤ (1−β_m) Σ_f,t D_mft` | `φ_m` | ≥ 0 |
| Ending stock | `I_n,f,21 ≥ E_nf` | `ε_nf` | ≥ 0 |

Here `[t=1]` is 1 on day 1 and 0 otherwise. On day 1, `I_n,f,0` is the constant `I⁰_nf`, so it moves to the right-hand side. A dock row exists only where a shipment can arrive that day.

## 2. The dual LP

**How it's derived:** for `min c'x` with `≥`-form rows, the dual maximizes `b'y` subject to `A'y ≤ c`. Each `≤` row becomes a `≥` row by multiplying by −1, which gives its dual a minus sign below. There is one dual constraint per primal variable.

**Objective:**

```
max  Σ_m,f,t D_mft λ_mft  −  Σ_n,f I⁰_nf λ_nf1
     − Σ_m,f,t D_mft ξ_mft  −  Σ_p,t H_p μ_pt  −  Σ_p,t Ō_p ψ_pt
     − Σ_n,t S̄_n ν_nt  −  Σ_n,t B̄_n δ_nt
     − Σ_m (1−β_m)(Σ_f,t D_mft) φ_m  +  Σ_n,f E_nf ε_nf
```

**Constraints, with the primal variable each comes from:**

| Primal variable | Dual constraint | In words |
|---|---|---|
| `x_pft` | `λ_pft − a_pf μ_pt ≤ c_pf` | A case's value at the plant can't exceed its production cost plus the line time it uses |
| `y_aft`, lane `i→j`, `t+L_a ≤ 21` | `λ_j,f,t+L_a − δ_j,t+L_a − λ_ift ≤ τ_a` | Value gained by moving a case can't exceed the cost of moving it |
| `I_nft`, `t < 21` | `λ_n,f,t+1 − λ_nft − ν_nt ≤ h_nf` | Value gained by waiting a day can't exceed the cost of waiting |
| `I_n,f,21` | `ε_nf − λ_n,f,21 − ν_n,21 ≤ h_nf` | The same on the last day, where the only reward is meeting the target |
| `u_mft` | `λ_mft − ξ_mft − φ_m ≤ π_mf` | A case's value at a market can't exceed the penalty for losing it |
| `o_pt` | `μ_pt − ψ_pt ≤ r_p` | A line hour's value can't exceed the overtime price |

**Together:** these say no arbitrage is left. No move, wait or purchase can still make money at these prices.

## 3. What each dual means

| Dual | Meaning | Unit | Sign convention |
|---|---|---|---|
| `λ_nft` | Value of one more case at node `n` on day `t` | CU/case | `∂Z*/∂(requirement) = +λ` |
| `μ_pt` | Value of one more line hour | CU/line hour | `∂Z*/∂H = −μ` |
| `ν_nt` | Value of room for one more case | CU/case | `∂Z*/∂S̄ = −ν` |
| `δ_nt` | Value of unloading one more case | CU/case | `∂Z*/∂B̄ = −δ` |
| `φ_m` | Value of allowing one more case of lost sales at a market | CU/case | `∂Z*/∂(allowance) = −φ` |
| `ψ_pt` | Value of one more allowed overtime hour | CU/line hour | `∂Z*/∂Ō = −ψ` |
| `ξ_mft` | Value of relaxing `u ≤ D`, which never binds in the base case | CU/case | `∂Z*/∂(limit) = −ξ` |
| `ε_nf` | Cost of requiring one more case at the end | CU/case | `∂Z*/∂E = +ε` |

**Solver sign:** HiGHS reports `∂Z*/∂(right-hand side)`, so a binding `≤` row shows a negative number. For P2 on day 19, HiGHS reports −416.38, so `μ = +416.38`, and one more hour lowers cost by 416.38.

## 4. Complementary slackness

At optimality, for every pair:

| Condition | Plain meaning |
|---|---|
| `μ_pt × (H_p + o_pt − Σ_f a_pf x_pft) = 0` | Spare line hours have no value |
| `ψ_pt × (Ō_p − o_pt) = 0` | Unused overtime allowance has no value |
| `ν_nt × (S̄_n − Σ_f I_nft) = 0` | Spare storage has no value |
| `δ_nt × (B̄_n − Σ_f A_nft) = 0` | Spare dock capacity has no value |
| `φ_m × ((1−β_m)Σ D − Σ u) = 0` | An unused fill allowance has no value |
| `ξ_mft × (D_mft − u_mft) = 0` | The lost-sales limit has no value unless everything is lost |
| `ε_nf × (I_n,f,21 − E_nf) = 0` | Stock above target earns no price |
| `x_pft × (c_pf − λ_pft + a_pf μ_pt) = 0` | A plant makes a family on a day only if its value covers its cost |
| `y_aft × (τ_a − λ_j,f,t+L_a + δ_j,t+L_a + λ_ift) = 0` | A lane is used only if the value gained covers its cost |
| `I_nft × (h_nf − λ_n,f,t+1 + λ_nft + ν_nt) = 0` | Stock is held only if waiting pays for itself |
| `u_mft × (π_mf − λ_mft + ξ_mft + φ_m) = 0` | Sales are lost only if serving costs at least the penalty |
| `o_pt × (r_p − μ_pt + ψ_pt) = 0` | Overtime is used only if a line hour is worth its price |

## 5. Primal-dual verification

Three separate checks, so a mistake in one can't hide in another:

| Check | Result |
|---|---|
| Primal objective, HiGHS | 534,614.3314 |
| **Dual LP built from section 2 and solved by itself** | **534,614.3314** |
| HiGHS's duals in the section 2 objective | 534,614.3314 |
| Dual feasibility: lowest reduced cost | −1.8e-15 (zero, within rounding) |
| Complementary slackness: largest product | 1.9e-12 |
| Re-solving with each priced limit moved: prices that match | 24 of 24 |

**Hand checks:** six shadow prices were worked out by hand first, and HiGHS matched each:

| Example | Shadow price | Working | Value |
|---|---|---|---|
| E1 | Capacity, day 2 | Penalty 100 − 6 to make and move | 94 |
| E1 | Capacity, day 1 | Same, less 1 for waiting a day | 93 |
| E3b | Fill rate | 6 to serve − penalty 1 | 5 |
| E7 | Ending stock | 3 + 1 + 2 | 6 |
| E9 | Capacity | The overtime price | 5 |
| E10 | Dock | 100 − 6 | 94 |

**The tests also confirm the checks can fail:** a flipped sign or an invented shadow price is detected.

### How unique are these numbers?

- **The plan is unique in practice:** no non-basic variable has a zero reduced cost.
- **The duals on limits are unique:** `μ`, `ν`, `δ`, `φ`, `ε`, `ψ` and `ξ` are identical in HiGHS's solution and the separately solved dual.
- **9 of the 378 case values `λ` differ.** 20 basic variables are at zero, which is primal degeneracy. Both solutions are valid, and a single number misleads at these points. The clearest cases are market day 1, where re-solving shows both values are real one-sided slopes:

| Market value on day 1 | HiGHS | Dual LP | Measured: one case less | Measured: one case more |
|---|---:|---:|---:|---:|
| Los Angeles, F1 | −2.67 | +31.96 | −2.67 | +31.96 |
| San Francisco, F2 | −2.23 | +48.77 | −2.23 | +48.77 |
| Dallas, F2 | −6.25 | +46.67 | −6.25 | +46.67 |
| Houston, F2 | −5.31 | +46.05 | −5.31 | +46.05 |
| Milwaukee, F2 | −4.31 | +42.66 | −4.31 | +42.66 |

Opening stock exactly equals day 1 demand, so this is a kink. One more case of demand is lost at the full penalty, and one less leaves a case to hold. **So don't quote a single day 1 market value.** The other four differences are at plants and a DC on days 2–4. See `results/duality/kinks.csv`.

## 6. Shadow prices

Non-zero prices appear only on the binding rows below.

| Constraint | Rows | Binding | Largest price | Sum of prices | Unit |
|---|---:|---:|---:|---:|---|
| Plant capacity | 42 | 3 | 416.38 | 799.73 | CU per line hour |
| Plant storage | 42 | 0 | 0 | 0 | CU per case |
| DC storage | 42 | 0 | 0 | 0 | CU per case |
| Market storage | 105 | 1 | 1.07 | 1.07 | CU per case |
| Dock | 140 | 7 | 2.75 | 6.53 | CU per case |
| Market fill rate | 5 | 0 | 0 | 0 | CU per case |
| Overtime cap | 42 | 0 | 0 | 0 | CU per line hour |
| Ending stock | 14 | 14 | 16.37 | 172.68 | CU per case |

**Plant capacity:**

| Plant, day | Price (CU per line hour) | Range where it holds (line hours) | Interpretation |
|---|---:|---|---|
| P2, day 19 | 416.38 | 13.08 to 16.84 | Just under overtime's 450, so overtime isn't bought |
| P2, day 18 | 208.19 | 11.56 to 16.84 | Worth exactly half of day 19 |
| P1, day 18 | 175.16 | 14.89 to 15.31 | Lowest of the three |

- **In cases:** at P2's day 19 rate, 416.38 per hour is about 2.51 CU per Food case of line time.
- **Against labor:** a regular crew costs 300 CU per hour (12 × 25), but labor isn't in this LP. Only P2 on day 19 is worth more than that, and only for an extra 0.08 hours before its price falls.

**Storage:** plant and DC storage never bind, so an extra case of space there is worth nothing. The only priced row is San Francisco on day 3, at 1.07 CU per case. It comes from opening stock moving early to San Francisco's cheap holding, not from a lasting shortage of space.

**Fill rate:** all prices are zero and every market is at 100%, because serving a case costs less than the penalty.

**Docks:**

| Where | Price (CU per case) | Why |
|---|---:|---|
| Phoenix DC, day 20 | 2.75 | Stock build-up for day 21 |
| Dallas, day 21 | 1.76 | Ending stock |
| Milwaukee, day 21 | 1.06 | Ending stock |
| Los Angeles, day 21 | 0.78 | Ending stock |
| Phoenix DC, day 19 | 0.13 | Stock build-up |
| San Francisco, day 3 | 0.06 | Early stock moves |

**Transport:** there's no limit row for trucks in this LP, so its dual information is each lane's reduced cost. Phoenix to Milwaukee is the only lane never used, and it would need to be 0.12 CU per case cheaper before it's used. See `results/duality/lanes.csv`.

**Ending stock:** the most expensive required case is Food at Milwaukee, at 16.37 CU, with Food at Houston just below at 16.36. The cheapest is Household at Kansas City, at 4.41 CU. The rule costs 45,024 CU in total. Prices are per extra case, so that total isn't price × target.

### What the case values show

Value builds along the chain, as the dual constraints require. For Food on a typical mid-horizon day, a case is worth about 5.9 CU at a plant, 7.4 at a DC and 9.3 at a market, averaged across sites.

**Some values are below zero: 31 rows on days 1–3, and 4 plant rows on day 21.** Extra stock can't be thrown away, so it has to be carried at high holding costs. Five of the day 1 values are the low ends of the kinks in section 5. On day 21, nothing can ship, so a case at a plant just pays holding: those four values equal minus each plant's holding cost.

That suggested opening stock is more than the plan wants. A direct test supports this, but only modestly:

| DC opening stock multiplier | Total cost | Change |
|---:|---:|---:|
| 0.25 | 565,463 | +5.77% |
| 0.5 | 536,490 | +0.35% |
| **0.75** | **533,029** | **−0.30%** |
| 0.9 | 533,208 | −0.26% |
| 1.0 | 534,614 | |
| 1.1 | 536,980 | +0.44% |
| 1.25 | 541,280 | +1.25% |

Opening stock costs nothing in this LP, because it's already paid for, so this reflects holding cost only. Of the levels tested, 75% is the cheapest, but the gain is small.

## 7. Sensitivity

### Local ranges vs. re-solving

These answer different questions:

| | Local range (from HiGHS) | Re-solving |
|---|---|---|
| **Question** | How far can *one* number move before the optimal basis changes? | What happens if a whole set of numbers changes? |
| **Limit-row range** | Shadow price stays the same; the plan's quantities may change | Always correct, at the points tested |
| **Cost range** | The plan stays exactly the same; cost changes linearly | Always correct, at the points tested |
| **Effort** | From one solve | One solve per point |

**Tested directly:** inside each range, the prediction is exact. Beyond it, it isn't:

| Item | Range | Point tested | Prediction | Re-solved | Error |
|---|---|---|---:|---:|---:|
| P2 line hours, day 19 | 13.08 to 16.84 | Range high, 16.84 | 534,689 | 534,689 | 0 |
| | | Beyond, 20.61 | 533,014 | 533,684 | −670 |
| Phoenix dock, day 20 | 2,410 to 2,538 | Range high, 2,538 | 534,719 | 534,719 | 0 |
| | | Beyond, 2,666 | 534,261 | 534,612 | −351 |
| Demand, Milwaukee F1, day 10 | 0 to 1,590 | Range ends | Exact | Exact | 0 |
| | | Beyond, 3,180 | 555,728 | 563,623 | −7,895 |

For costs, moving P2's day 19 F1 unit cost within 6.120 to 6.241 leaves the plan unchanged. Just beyond the range, at 6.363, 1,582 cases of decisions move. The full tables are `ranging_limits.csv` and `ranging_costs.csv`.

**These ranges are for a single row or variable.** A policy such as "raise all capacity by 10%" changes many numbers at once, so it needs a re-solve.

### Re-solved experiments

Each row is a full re-solve. Production and shipments moved are the share of base-plan cases that end up somewhere different. Prediction error compares the first-order estimate from the base duals with the true re-solved cost.

**Production capacity (all plants):**

| Multiplier | Total cost | Change | Prediction error | Overtime hours | Lost cases | Production moved |
|---:|---:|---:|---:|---:|---:|---:|
| 0.5 | 580,113 | +8.51% | −6.71% | 71 | 0 | 10% |
| 0.7 | 545,526 | +2.04% | −1.28% | 11 | 0 | 6% |
| 0.9 | 536,396 | +0.33% | −0.09% | 0 | 0 | 2% |
| 1.0 | 534,614 | | | 0 | 0 | |
| 1.1 | 534,147 | −0.09% | −0.16% | 0 | 0 | 2% |
| 1.5 | 533,444 | −0.22% | −1.01% | 0 | 0 | 2% |

Even at half capacity, nothing is lost, as overtime and earlier production fill the gap. Extra capacity above the base is worth little: at most 0.22%.

**Inventory capacity (all sites):**

| Multiplier | Total cost | Change |
|---:|---:|---:|
| 0.5 | Infeasible | |
| 0.6 | 535,641 | +0.19% |
| 0.75 | 535,091 | +0.09% |
| 1.0 | 534,614 | |
| 1.25 | 534,573 | −0.01% |
| 2.0 | 534,573 | −0.01% |

Storage barely matters until it can't hold the ending target. At 0.5, Dallas's storage of 532 cases falls just under its 532.15-case ending target. Rounding in the storage limit is why this case fails narrowly.

**Holding costs:**

| Multiplier | Total cost | Change | Prediction error |
|---:|---:|---:|---:|
| 0.01 | 488,749 | −8.58% | +2.63% |
| 0.5 | 515,846 | −3.51% | +0.41% |
| 1.0 | 534,614 | | |
| 1.5 | 548,687 | +2.63% | +0.47% |
| 2.0 | 561,459 | +5.02% | +1.16% |

**Transport costs:**

| Multiplier | Total cost | Change | Prediction error | Shipments moved |
|---:|---:|---:|---:|---:|
| 0.25 | 358,522 | −32.94% | +1.83% | 10% |
| 0.5 | 418,270 | −21.76% | +0.79% | 4% |
| 1.0 | 534,614 | | | |
| 1.5 | 646,861 | +21.00% | +0.12% | 2% |
| 2.0 | 756,260 | +41.46% | +0.58% | 6% |

Cost is almost linear here, and the local prediction stays good, because routes barely change.

**Shortage penalties:**

| Multiplier | Total cost | Change | Lost cases | Lowest fill | Sum of fill prices |
|---:|---:|---:|---:|---:|---:|
| 0.02 | 502,453 | −6.02% | 3,399 | 95.0% | 43.34 |
| 0.1 | 510,979 | −4.42% | 3,399 | 95.0% | 30.76 |
| 0.25 | 526,965 | −1.43% | 3,399 | 95.0% | 7.17 |
| 0.3 | 531,867 | −0.51% | 2,261 | 95.0% | 0.36 |
| 0.35 | 534,198 | −0.08% | 702 | 98.2% | 0 |
| 0.45 | 534,614 | +0.00% | 13 | 100.0% | 0 |
| 0.5 and above | 534,614 | | 0 | 100% | 0 |

At half the penalty or more, nothing changes. **The base first-order prediction misses this completely,** because the base plan loses nothing, so it predicts no change at any penalty. Below about 0.3, the 95% target binds and acts as a backstop.

**Demand levels:**

| Multiplier | Total cost | Change | Prediction error | Lost cases | All lost on day 1? | Sum of capacity prices |
|---:|---:|---:|---:|---:|---|---:|
| 0.7 | 403,668 | −24.49% | −2.81% | 0 | | 208 |
| 0.9 | 488,372 | −8.65% | −0.24% | 0 | | 256 |
| 1.0 | 534,614 | | | 0 | | 800 |
| 1.05 | 564,784 | +5.64% | −1.14% | 161 | Yes | 800 |
| 1.1 | 595,620 | +11.41% | −2.28% | 322 | Yes | 1,041 |
| 1.3 | 723,631 | +35.36% | −6.46% | 966 | Yes | 2,778 |
| 1.5 | 868,172 | +62.39% | −11.11% | 1,609 | Yes | 6,594 |

**A caveat on higher demand:** opening market stock stays at the base day 1 forecast, so all these lost sales are on day 1, where nothing else can arrive. They come from that fixed opening position, not from a lack of capacity. Ending targets also stay fixed. Cost rises faster than demand because capacity tightens: the sum of capacity prices climbs from 800 to 6,693.

**10% swing in each parameter:**

| Parameter | 10% lower | 10% higher |
|---|---:|---:|
| Demand | −8.65% | +11.41% |
| Transport | −4.27% | +4.22% |
| Holding | −0.63% | +0.60% |
| Capacity | +0.33% | −0.09% |
| Storage | +0.03% | −0.01% |
| Shortage penalty | 0 | 0 |

## 8. Envelope theorem

**Statement:** for an LP, the optimal cost `Z*` is a convex, piecewise-linear function of a limit. Where it's differentiable, its slope is the shadow price:

```
∂Z*/∂H_pt = −μ_pt ≤ 0
```

**Why the minus sign:** `μ ≥ 0` is defined as the *value* of an hour. More hours can only lower a minimum cost, so the slope is negative or zero.

**Why only direct effects count:** the plan re-optimizes when `H` changes, but at the optimum those re-routing effects cancel to first order. That's the envelope theorem: only the direct effect of relaxing the limit remains.

**One plant across all days:** raising a plant's daily hours by one changes all 21 rows, so:

```
dZ*/dH_p = −Σ_t μ_pt
```

| Plant | Base hours | Sum of shadow prices | Envelope prediction | Measured, hours lower | Measured, hours higher |
|---|---:|---:|---:|---:|---:|
| P1 | 15.24 | 175.16 | −175.16 | −175.16 | −175.16 |
| P2 | 16.76 | 624.57 | −624.57 | −624.57 | −624.57 |

**The whole curve:** `results/duality/figures/envelope_theorem.png` plots cost against hours from 4 to 24 a day.
- Cost falls in straight segments, and each segment is shallower than the last, so the curve is convex.
- The slope from HiGHS's duals tracks the measured slope along the curve.
- At high hours, the slope reaches zero: extra capacity is worth nothing.
- Steps in the slope are kinks. There, the shadow price is any value between the left and right slopes, and a solver reports just one of them.

## 9. Management interpretation of the bottlenecks

**1. The plant's bottleneck is really the end-of-horizon rule.**

| Case | Priced capacity rows | Sum of capacity prices |
|---|---:|---:|
| Base | 3 | 800 |
| Without ending stock | **0** | **0** |
| Holding costs × 0.1 | 2 | 62 |
| Realistic-cost preset | 2 | 11 |
| Demand × 1.3 | 10 | 2,778 |

Capacity is tight only on days 18–19, because that's the last chance to build day 21 stock at both plants, and high holding costs make building earlier expensive. **So don't invest in capacity on this evidence.** Smoothing the build-up or reviewing the ending target would do more. Real capacity pressure appears only with much higher demand.

**2. Control transport first.** It's 42% of cost, and a 10% change moves total cost by about 4.2%. Unit costs, routes and truck loads are where the largest controllable savings are.

**3. Demand is the largest risk.** A 10% rise adds 11.4%, more than a 10% fall saves, so upside demand needs the most planning. Part of this comes from the fixed opening stock, and later layers will test it properly.

**4. Early stock positions matter a little.** Case values below zero show that the network starts with somewhat more stock than the plan wants, given these holding costs. Cutting DC opening stock to 75% saves only 0.30%, and cutting it to 50% costs more, so this isn't a priority. Real holding costs may also be much lower.

**5. Storage and docks are minor.** Storage is almost never priced, and dock prices are small and short-lived.

**6. The fill target isn't what protects service here.** Serving is simply cheaper than losing sales. The target only acts as a backstop if penalties fall below about 30% of current values.

## 10. Limits of these results

- **Costs are synthetic,** so read these results as relative comparisons, not dollars. Holding costs are from the published abstract ranges, and the realistic preset cuts capacity prices from 800 to 11. **The capacity findings depend heavily on that assumption.**
- **The LP has no setups, labor or whole trucks.** Layers 4–5 will change these prices, and capacity will likely matter more once changeovers use line hours.
- **Demand is treated as certain,** with no outages.
- **Shadow prices apply to the LP only.** Duals don't carry over directly to a MILP.

## 11. Files

| File | Contents |
|---|---|
| `results/duality/summary.md` | All tables |
| `results/duality/shadow_prices_all.csv` | Every shadow price |
| `results/duality/case_values_lambda.csv` | Every case value |
| `results/duality/ranging_limits.csv`, `ranging_costs.csv` | HiGHS local ranges, every row and variable |
| `results/duality/local_vs_resolve.csv` | Ranges tested by re-solving |
| `results/duality/sensitivity_experiments.csv` | All re-solves |
| `results/duality/envelope_curves.csv` | Envelope data |
| `results/duality/figures/` | Five charts |
| `src/northstar/lp/duality.py` | Dual derivation in code, extraction and verification |
| `src/northstar/lp/sensitivity.py` | Experiments and ranges |
| `run_duality.py`, `tests/test_duality.py` | Run and test |
