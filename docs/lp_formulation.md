# Layer 1: multi-period production-distribution LP

**In plain words:** this model decides, for each of 21 days, how much each plant makes and how much moves along each lane, so that total cost is as low as possible. Goods take time to travel, sites have limits, each market must get at least 95% of its demand, and the network must finish with enough stock to carry on after day 21.

The model is deterministic: it treats the demand forecast as if it were certain. All variables are continuous, so 3.7 cases is allowed. There are no setups, whole truck trips, workers, outages or scenarios yet.

- **Results:** `results/lp/summary.md`
- **Checks:** `results/lp/validation_report.md`
- **Assumptions:** `assumptions.md`
- **Excel version:** `excel/NorthStar_LP_Model.xlsx`

## 1. Sets and indices

| Symbol | Meaning | Values in the data |
|---|---|---|
| `p ∈ P` | Plants | P1, P2 |
| `d ∈ D` | Distribution centres (DCs) | D1, D2 |
| `m ∈ M` | Markets | M1–M5 |
| `n ∈ N` | Nodes that hold stock: all of the above | 9 |
| `f ∈ F` | Product families | F1, F2 |
| `a ∈ A` | Lanes, each with one origin and one destination | 14 |
| `t ∈ T` | Days | 1, …, 21 |
| `in(n)`, `out(n)` | Lanes arriving at, and leaving, node `n` | From `lanes.csv` |

A **case** is one box of 12 items.

## 2. Parameters

| Symbol | Meaning | Unit | Source column |
|---|---|---|---|
| `D_mft` | Demand (point forecast) | cases/day | `demand_scenarios.forecast_cases` |
| `c_pf` | Production cost | CU/case | `production_params.unit_production_cost` |
| `a_pf` | Line time | line hours/case | `production_params.hours_per_case` |
| `H_p` | Line hours available (C = 1.75) | line hours/day | `production_params.line_hours_per_day` |
| `Ō_p` | Overtime cap | line hours/day | `labor.overtime_cap_hours_per_day` |
| `r_p` | Overtime cost = overtime rate × crew size | CU/line hour | `labor.overtime_rate`, `labor.crew_size` |
| `h_nf` | Holding cost | CU/case-day | `inventory_params.holding_cost_per_case_day` |
| `I⁰_nf` | Opening stock | cases | `inventory_params.initial_inventory_cases` |
| `E_nf` | Minimum stock at the end of day 21 | cases | `inventory_params.safety_stock_cases` |
| `S̄_n` | Storage limit | cases | `nodes.storage_capacity_cases` |
| `B̄_n` | Dock limit: most cases a site can receive in a day | cases/day | `nodes.dock_capacity_cases_per_day` |
| `L_a` | Lead time | days | `lanes.lead_time_days` |
| `τ_a` | Transport cost per case | CU/case | `lanes.cost_per_case` + `lanes.cost_per_trip` ÷ truck capacity |
| `π_mf` | Shortage penalty | CU/case | `market_params.shortage_penalty_per_case` |
| `β_m` | Fill-rate target | fraction | `market_params.fill_rate_target` |

CU is a synthetic cost unit.

**Truck cost per case:** the LP can't count whole trucks, so each trip's cost is spread over a full truck of 1,000 cases. For example, Phoenix to Los Angeles costs 0.25 + 1,220.47 ÷ 1,000 = 1.47 CU per case. This makes distance matter, and it assumes full trucks, which understates cost until Layer 5 adds real trips.

## 3. Decision variables

All are continuous and non-negative. Python names are in brackets.

| Symbol | Meaning | Unit | Exists for |
|---|---|---|---|
| `x_pft` (`make`) | Production | cases/day | Every plant, family, day |
| `y_aft` (`ship`) | Cases dispatched on day `t` | cases/day | Lanes and days where `t + L_a ≤ 21` |
| `I_nft` (`stock`) | Stock at end of day, at plants, DCs and markets | cases | Every node, family, day |
| `u_mft` (`short`) | Lost sales | cases/day | Every market, family, day |
| `o_pt` (`overtime`) | Overtime | line hours/day | Every plant, day |

## 4. Objective

```
min  Σ_p,f,t c_pf x_pft  +  Σ_n,f,t h_nf I_nft  +  Σ_a,f,t τ_a y_aft  +  Σ_m,f,t π_mf u_mft  +  Σ_p,t r_p o_pt
```

Reading the units: each term is `(CU/case) × (cases)`, holding is `(CU/case-day) × (cases held for one day)`, and overtime is `(CU/line hour) × (line hours)`. Everything is in CU, so the terms can be added.

## 5. Constraints

### Transportation timing (constraint 4): the arrival term

**Meaning:** a shipment sent on day `t` isn't available at its destination until day `t + L`. Every balance below uses this one definition, so no shipment can arrive early.

**Indices:** node `n`, family `f`, day `t`.

```
A_nft = Σ_a∈in(n), t−L_a ≥ 1  y_a,f,t−L_a
```

**Units:** cases/day. Arrivals may be used on their arrival day, including being shipped straight onward, which matches the deck's balance equation.

**Shipments after the horizon:** a shipment is allowed only if `t + L_a ≤ 21`. Later ones aren't variables at all.

This is needed because, otherwise, a shipment would leave the balance and never arrive, so the model could dump stock onto a truck on the last day to avoid holding cost. The rule has a consequence: nothing ships on day 21, and 2-day lanes stop after day 19.

### Pipeline stock and initial inventory (constraint 5)

**Meaning:** the plan starts from what's already in the network. Markets open with their day 1 forecast, because nothing can reach them on day 1. Nothing is in transit at the start.

```
I_n,f,0 = I⁰_nf
```

Cases sent during the horizon but not yet arrived are tracked by the lag itself, so they need no extra variable: `in transit on lane a at end of day t = Σ_j=t−L_a+1..t y_afj`.

### Plant inventory balance (constraint 1)

**Meaning:** stock at the end of today equals yesterday's stock, plus what was made today, minus what left today.

**Indices:** every `p, f, t`.

```
I_pft = I_p,f,t−1 + x_pft − Σ_a∈out(p) y_aft
```

**Units:** cases = cases + cases − cases. Production is available for shipment on the day it's made.

### DC inventory balance (constraint 2)

**Meaning:** same idea, with arrivals in place of production.

**Indices:** every `d, f, t`.

```
I_dft = I_d,f,t−1 + A_dft − Σ_a∈out(d) y_aft
```

**Units:** cases.

### Market demand balance (constraint 3)

**Meaning:** each day, a market's stock changes by what arrives, minus demand, plus any demand it fails to serve. Lost sales are gone for good.

**Indices:** every `m, f, t`.

```
I_mft = I_m,f,t−1 + A_mft + u_mft − D_mft
u_mft ≤ D_mft
```

**Units:** cases. The second line stops the model from creating free stock by "losing" more than the demand (ruling A6).

### Plant production capacity (constraint 6)

**Meaning:** production can't use more line hours than the plant has, plus any paid overtime up to its cap.

**Indices:** every `p, t`.

```
Σ_f a_pf x_pft ≤ H_p + o_pt
o_pt ≤ Ō_p
```

**Units:** `(line hours/case) × (cases/day)` = line hours/day.

### Plant, DC and market storage capacity (constraints 7 and 8)

**Meaning:** end-of-day stock, across both families, must fit in the building.

**Indices:** every `n, t`.

```
Σ_f I_nft ≤ S̄_n
```

**Units:** cases. One case of either family takes the same space.

### Dock limits

**Meaning:** a site can only unload so many cases a day.

**Indices:** every DC or market `n`, every `t`.

```
Σ_f A_nft ≤ B̄_n
```

**Units:** cases/day. Plants have no inbound lanes, so this doesn't apply to them.

### Market fill rate (constraint 9)

**Meaning:** over the whole horizon, each market must receive at least the share `β` of its demand. It's measured per market, across both families, as in the deck.

**Indices:** every `m`.

```
Σ_f,t u_mft ≤ (1 − β_m) Σ_f,t D_mft
```

**Units:** cases. This is a hard limit, as in the deck. Ruling A1 softens it only in the stochastic layers.

### Ending stock

**Meaning:** the plan must finish with enough stock to carry on after day 21. DCs must hold their safety stock. Markets must hold about one day of mean demand, because a DC shipment sent on day 22 can't reach a market until day 23.

**Indices:** every `n, f` with a target above zero.

```
I_n,f,21 ≥ E_nf
```

**Units:** cases.

### Non-negativity

```
x_pft, y_aft, I_nft, u_mft, o_pt ≥ 0
```

## 6. Dimensional check

| Equation | Left side | Right side |
|---|---|---|
| Plant, DC and market balance | cases | cases + cases − cases |
| Capacity | (hours/case)(cases/day) = hours/day | hours/day |
| Storage, ending stock | cases | cases |
| Dock | cases/day | cases/day |
| Fill rate | cases | (fraction)(cases) |
| Objective | (CU/case)(cases) = CU | CU |

Daily quantities are summed over one-day periods, so one day's flow in cases/day adds directly to stock in cases.

## 7. Decisions behind this version

All are in `decisions.md`, and each assumption's validation is in `assumptions.md`.

| Topic | Decision | Why |
|---|---|---|
| Transport cost | Truck cost per case | Without it every lane costs 0.25, and routes are arbitrary (section 9) |
| Market stock | Allowed, with no daily minimum | Forecasts are certain here, so a daily minimum adds cost with no benefit |
| Overtime | Allowed, up to 4 hours a day | Ruling A11 |
| Dock limits | Included | Deck |
| Day 1 supply | Opening market stock | With no supply on day 1, San Francisco's 5.03% day 1 demand makes the 95% target impossible |
| Ending stock | At DCs and markets | Prepares for day 22 |

**Change from the task text:** Task 2's list had no market stock, overtime or dock limits, and its objective had no overtime. The project owner added them. The original version stays available as the `task2_literal` case.

## 8. Hand-calculated examples

These run before the full model, and the run stops if any disagrees.

All use one plant P, one DC D, one market M and one family F. Lanes are P-D (1 day, 1 CU/case) and D-M (1 day, 2 CU/case). Production costs 3 CU/case and takes 1 line hour/case. So a case costs 3 + 1 + 2 = 6 CU to make and deliver, and takes at least 2 days.

| Example | Setup | Working by hand | Answer |
|---|---|---|---|
| **E1** Lead times force a shortage | 4 days. Demand 10 on day 3, 20 on day 4. Capacity 10 a day. Penalty 100. β = 0.5 | Only days 1–2 can make goods that arrive by day 4, so at most 20 cases are served and 10 are lost. Fill = 20/30 = 67%. Cost = 20 × 6 + 10 × 100 | **1,120** |
| **E2** Stock waits where it's cheaper | 4 days. Demand 20 on day 4. Capacity 10. Plant holding 1, DC holding 2 | Make 10 on each of days 1 and 2. The day 1 batch waits a day, at the plant for 10 × 1. Cost = 20 × 6 + 10 | **130** |
| **E3a** No target | 3 days. Demand 10 on day 3. Penalty 1. β = 0 | Serving costs 6 and losing costs 1, so lose all. Cost = 10 × 1 | **10** |
| **E3b** Target binds | Same, with β = 0.8 | At most 2 lost, 8 served. Cost = 8 × 6 + 2 × 1 | **50** |
| **E4** Opening positions | 2 days. Demand 5, then 4. Pipeline 5 arriving day 1 at M. DC stock 4 | Day 1 is served by the pipeline, already paid for. Ship 4 from the DC on day 1 for day 2, at 2 CU each. Cost = 4 × 2 | **8** |
| **E5** No day 1 supply | 2 days. Demand 10 on day 1. β = 0.95 | Nothing can arrive on day 1, and total demand is 10, so fill can't exceed 0% | **Infeasible** |
| **E6** Free in-transit stock | 2 days. No demand. Plant stock 5. Plant holding 10, DC holding 2 | Staying costs 5 × 10 × 2 = 100. Shipping on day 1 costs 5 × 1, then only day 2 at the DC, 5 × 2 × 1 = 10. Day 1 in transit is free. Cost = 15 | **15** |
| **E7** Ending stock | 2 days. No demand. 5 cases required at D on day 2 | Make and move 5 on day 1: 5 × 3 + 5 × 1. Hold at D on day 2: 5 × 2. Cost = 15 + 5 + 10 | **30** |
| **E8** Opening market stock | 2 days. Demand 5, then 2. Market opens with 7. Market holding 1 | Serve 5 on day 1. The remaining 2 wait one night: 2 × 1. Cost = 2 | **2** |
| **E9** Overtime | 3 days. Demand 15 on day 3. Capacity 10. Overtime 5 CU/hour | Only day 1 production arrives in time, so make 15 using 5 overtime hours. Cost = 15 × 6 + 5 × 5 | **115** |
| **E10** Dock limit | 3 days. Demand 10 on day 3. Market dock 6. Penalty 100 | At most 6 can arrive, and 4 are lost. Cost = 6 × 6 + 4 × 100 | **436** |

All eleven match the solver. **E1 was also solved separately with Excel's own Solver, which gave 1,120.**

## 9. What the results show

**Base optimal objective: 534,614.33 CU.** (534,722.17 before your decision of 2026-11-07 to give every site a dock limit of at least one full truck, which raised Houston from 563 to 1,000 cases a day.)

| Cost | CU | Share |
|---|---:|---:|
| Production | 275,236 | 51.5% |
| Transport | 226,045 | 42.3% |
| Holding | 33,334 | 6.2% |
| Shortage | 0 | 0% |
| Overtime | 0 | 0% |

Every market reaches a 100% fill rate.

| Case | Total cost | Change from base |
|---|---:|---:|
| Base | 534,614 | |
| Without truck cost per case | 318,348 | −40.5% |
| Without ending stock | 489,591 | −8.4% |
| Without overtime | 534,614 | None: never used |
| Without dock limits | 533,756 | −0.2% |
| C = 1.5 | 537,624 | +0.6% |
| C = 2.0 | 533,981 | −0.1% |
| Realistic-cost preset | 488,711 | −8.6% |
| Unit costs at 70% of price (preset P4) | 1,669,607 | +212.3% |
| Earlier version (Task 2 as written, with an opening pipeline) | 289,562 | −45.8% |

**Unit costs at 70% of price (preset P4, your choice).** Every market still gets 100% of its demand. Even with thin margins, the cheapest route to every market costs less than a lost sale (food 23.60 against a penalty of at least 30.70; household 34.43 against 42.66), so the plan still serves everyone. The 95% target stays inactive in this deterministic model.

**1. Truck cost is what makes routes meaningful.** With a flat 0.25 per case, the earlier version's routes were arbitrary: at exactly the same cost, case-miles could fall from 120.2 to 97.8 million (`results/lp/route_ties.md`). With truck cost, cases mostly take nearby routes, and Phoenix to Milwaukee goes unused.

**2. The network ends with the required stock.** Every node finishes at or above its target. Requiring this adds 45,024 CU, or 9.2% above the cost without the rule.

**3. Opening stock moves downstream early.** Production is zero on days 1–2 and small on day 3, while opening stock flows out, because the plan moves it to cheaper-holding nodes. That partly reflects the published holding costs, so don't read it as an operating recommendation. Some of those first-day moves use long lanes, such as Kansas City to San Francisco.

**4. The fill-rate target never binds,** because serving a case costs far less than the penalty. Expect its shadow price to be zero in Layer 2. It could still matter with outages or scenarios.

**5. Capacity binds only briefly.** P1 averages 44% of its line hours and P2 60%, with each full on only a day or two near the end, so C changes cost by under 1%. Overtime is used only at C = 1.5.

**6. Dock limits bind slightly,** during the early stock moves and the build-up for ending stock.

**7. Layer 4 implications.** Each plant makes both families on 17 of 21 days, so changeovers should matter there. This suggests your cost constraint is working. Layer 4 later found that, under the published changeover costs, the plants stop making both families altogether (`milp_formulation.md`).

**8. This plan understates cost.** It has no setups or workers, and it assumes full trucks and free in-transit holding.

## 10. How the code works

| File | Job, in plain words |
|---|---|
| `src/northstar/lp/data.py` | Reads the CSV files into one simple package of numbers |
| `src/northstar/lp/model.py` | Writes the equations above in Pyomo, the language for describing models |
| `src/northstar/lp/solver.py` | Hands the model to HiGHS, the solver that finds the best plan, and reports whether it succeeded |
| `src/northstar/lp/results.py` | Copies the answer into ordinary tables and CSV files |
| `src/northstar/lp/validation.py` | Re-checks the answer using separate arithmetic, without trusting the model |
| `src/northstar/lp/examples.py` | The hand-calculated examples |
| `src/northstar/lp/reporting.py` | Writes the summary, validation report and charts |
| `src/northstar/excel_model.py` | Builds the Excel version |
| `run_lp.py`, `run_excel.py` | Run everything in order |
| `tools/verify_excel.ps1` | Tests the workbook in real Excel |
| `tests/test_lp.py` | Confirms each validation check can actually catch a fault |

**Why the validator is separate:** if the checks reused the model's equations, a mistake in an equation would be repeated in its own check. So the validator rebuilds arrivals from dispatch dates and lead times, and recalculates cost from the output tables. The Excel formulas are a third, separate version of the same logic.
