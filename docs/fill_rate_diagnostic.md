# Why doesn't the fill-rate constraint bind?

**Updated for the Houston dock change (2026-11-07):** Houston can now unload one full truck a day (1,000 cases, was 563). The conclusions are unchanged. The penalty threshold for the first lost sale moved from 0.46 to 0.43 times, because serving Houston got cheaper.

A diagnostic of the Layer 1 base LP. No model or data file was changed: every experiment ran on an in-memory copy. Tables are in `results/fill_rate_diagnostic/report.md`.

## The short answer

**The constraint is correct, but it never gets a chance to matter. Serving a customer is always much cheaper than losing the sale, so the plan serves everyone even without the rule.**

Think of a shop told "sell to at least 95% of customers" when every sale makes a big profit. The shop would sell to all of them anyway, so the rule changes nothing. That's a sign of how the costs are set, not of a broken rule.

The deeper reason is in the data. Penalties use real M5 prices, but unit costs come from an abstract published range, so products look very profitable: unit cost is 18–20% of price for Food, and about 4% for Household.

## 1. Achieved fill rates

| Market | Demand (cases) | Lost | Achieved | Required | Slack (points) | Allowed to lose (cases) |
|---|---:|---:|---:|---:|---:|---:|
| M1 Los Angeles | 14,181.5 | 0 | 100% | 95% | 5.0 | 709.1 |
| M2 San Francisco | 14,054.7 | 0 | 100% | 95% | 5.0 | 702.7 |
| M3 Dallas | 11,698.4 | 0 | 100% | 95% | 5.0 | 584.9 |
| M4 Houston | 6,130.9 | 0 | 100% | 95% | 5.0 | 306.5 |
| M5 Milwaukee | 21,920.3 | 0 | 100% | 95% | 5.0 | 1,096.0 |

The plan leaves its whole 3,399-case allowance unused.

## 2. Is the constraint built correctly? Yes

**40 of 40 checks pass, for all 5 markets:**

| What was checked | Result |
|---|---|
| The row adds up exactly that market's lost sales: 2 families × 21 days = 42 terms | Correct |
| Every coefficient is 1 | Correct |
| Right-hand side = 5% of total demand | Correct |
| It's an upper limit on lost sales | Correct |
| Demand in the results equals the forecast in the data | Correct |
| Supplied + lost = demand, where supplied = opening stock + arrivals − ending stock | Correct |
| Fill rate calculated from supplied = fill rate calculated from lost | Correct |
| The row's value = lost sales in the results | Correct |

**The decisive test is that it works when it's needed.** With penalties cut to 10%, every market lands at **exactly 95.00%**, with a positive shadow price. So it's non-binding, not broken. The hand example E3b shows the same thing on a small scale.

## 3. Capacity utilization

| Plant | Average use | Days at 100% | Overtime hours | Line hours used / available |
|---|---:|---:|---:|---:|
| P1 | 43.7% | 1 of 21 | 0 | 139.9 / 320.0 |
| P2 | 59.7% | 2 of 21 | 0 | 210.2 / 352.0 |

**% of line hours used, by day:**

| Day | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 | 16 | 17 | 18 | 19 | 20 | 21 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **P1** | 0 | 0 | 0 | 50 | 67 | 52 | 47 | 43 | 43 | 49 | 61 | 64 | 49 | 44 | 43 | 43 | 49 | **100** | 98 | 16 | 0 |
| **P2** | 0 | 0 | 25 | 83 | 87 | 74 | 60 | 69 | 71 | 72 | 88 | 91 | 64 | 60 | 60 | 61 | 69 | **100** | **100** | 19 | 0 |

**Capacity isn't fully used.** It's only full on days 18–19, for the ending-stock build. Days 1–3 are low because opening stock is used first, and days 20–21 are low because later production can't reach the markets in time.

## 4. Inventory

| Type | Opening (cases) | Average end of day | Ending, day 21 | Required at end | Unused above requirement |
|---|---:|---:|---:|---:|---:|
| Plants | 2,974.5 | 26.3 | 0 | 0 | **0** |
| DCs | 8,923.6 | 172.4 | 910.7 | 910.7 | **0** |
| Markets | 3,218.9 | 470.5 | 2,974.5 | 2,974.5 | **0** |

**There's no unused stock.** Every site ends exactly at its requirement. Opening stock of 15,117 cases is 22% of total demand, and all of it gets used. Most sites hold no stock on most days. The full table by site and family is in the report.

## 5. Lost sales

**Lost sales are exactly zero, not just below the limit.** For all 10 market-family pairs, the total, the largest single day, and the number of days above zero are all 0.

## 6. Cost incentives

For each market and family, losing a case compared with serving one:

| Market, family | Penalty for a lost case | Cheapest make-and-deliver cost | Penalty ÷ cost | Highest real cost to serve one more | Gap |
|---|---:|---:|---:|---:|---:|
| M1 F1 | 31.96 | 9.02 | 3.5 × | 12.54 | 19.42 |
| M1 F2 | 50.66 | 5.02 | 10.1 × | 8.54 | 42.13 |
| M2 F1 | 31.98 | 9.90 | 3.2 × | 12.65 | 19.33 |
| M2 F2 | 48.77 | 5.90 | 8.3 × | 8.65 | 40.12 |
| M3 F1 | 30.84 | 9.01 | 3.4 × | 13.28 | 17.56 |
| M3 F2 | 46.67 | 4.60 | 10.1 × | 9.50 | 37.17 |
| M4 F1 | 31.81 | 9.59 | 3.3 × | 12.08 | 19.73 |
| M4 F2 | 46.05 | 5.18 | 8.9 × | 8.32 | 35.05 |
| M5 F1 | 30.70 | 8.97 | 3.4 × | 12.54 | 18.16 |
| M5 F2 | 42.66 | 4.57 | 9.3 × | 8.77 | 33.89 |

"Highest real cost" includes holding and tight days, and comes from the model's shadow prices. It excludes day 1, where the value sits at a kink. **The penalty is well above it for every pair, with a gap of 18–42 CU per case.**

**The penalty is more than high enough.** Re-solving at lower penalties finds where behaviour changes:

| Event | Penalty multiple |
|---|---:|
| Sales start to be lost | **Below 0.430** (the model's shadow prices predicted 0.4306, and re-solving found 0.4302–0.4306) |
| The 95% target starts to bind | **Below 0.310** |

So penalties could fall by more than half before one sale is lost.

**Why the gap is so large:** the two costs come from different sources.

| Plant, family | Unit cost | Real M5 price per case | Unit cost as share of price |
|---|---:|---:|---:|
| P1, Food | 5.63 | 31.34 | 18.0% |
| P2, Food | 6.13 | 31.34 | 19.6% |
| P1, Household | 1.63 | 46.87 | 3.5% |
| P2, Household | 1.73 | 46.87 | 3.7% |

## 7. Controlled experiments

Each changes one thing from the base case. Total stock is the average across all sites at the end of each day.

### The ones you asked for

| Experiment | Status | Total cost | Change | Lowest fill | Lost cases | Production | Average stock |
|---|---|---:|---:|---:|---:|---:|---:|
| **Base case** | Optimal | 534,614 | | 100% | 0 | 56,754 | 671 |
| **Fill constraint removed** | Optimal | 534,614 | **0** | 100% | 0 | 56,754 | 671 |
| **Target 98%** | Optimal | 534,614 | **0** | 100% | 0 | 56,754 | 671 |
| **Target 99%** | Optimal | 534,614 | **0** | 100% | 0 | 56,754 | 671 |
| **C = 1.5** | Optimal | 537,624 | +0.56% | 100% | 0 | 56,754 | 745 |

**In plain words:** removing the rule or tightening it changes nothing at all. Tighter capacity costs a little more, because some production moves earlier and waits, plus 0.13 hours of overtime. Nobody goes unserved.

### Further tests: what would make it bind?

| Experiment | Status | Total cost | Change | Lowest fill | Lost cases | Markets at limit |
|---|---|---:|---:|---:|---:|---:|
| Target 100% | Optimal | 534,614 | 0 | 100% | 0 | Allowance is 0 |
| **Penalty × 0.1, target 95%** | Optimal | 510,979 | −4.42% | **95.00%** | 3,399 | **All 5** |
| **Penalty × 0.1, no constraint** | Optimal | 286,086 | −46.5% | **20.8%** | 47,556 | |
| Penalty × 0, no constraint | Optimal | 99,974 | −81.3% | 21.5% | 52,869 | |
| Capacity × 0.5 | Optimal | 580,113 | +8.51% | 100% | 0 | |
| Capacity × 0.3 | Optimal | 734,974 | +37.48% | **95.00%** | 2,958 | **2** |
| Capacity × 0.2, × 0.1, × 0.05 | **Infeasible** | | | | | |
| Capacity × 0.5 or × 0.4, no overtime | **Infeasible** | | | | | |
| Unit cost 70% of price | Optimal | 1,668,767 | +212% | 100% | 0 | |
| **Unit cost 80% of price** | Optimal | 1,866,712 | +249% | 98.9% | 372 | |
| **Unit cost 90% of price** | Optimal | 2,056,355 | +285% | **95.00%** | 2,372 | **3** |
| Plant and DC opening stock × 0.5 | Optimal | 541,187 | +1.23% | 100% | 0 | |
| Plant and DC opening stock × 0.25 | Optimal | 575,608 | +7.67% | 97.5% | 811 | |
| No plant or DC opening stock | Optimal | 654,593 | +22.44% | 95.3% | 3,041 | |
| No market opening stock, target 95% | **Infeasible** | | | | | |
| No market opening stock, target 94% | Optimal | 647,865 | +21.18% | 95.0% | 3,219 | |

**Sales begin to be lost once capacity falls below about 0.40 of base,** with overtime allowed.

### Why the infeasible cases are infeasible

These aren't hidden or left unexplained. Each was re-tested without the fill constraint, to find the best any plan could possibly do:

| Case | Fewest cases the network can lose | Allowed | Proof |
|---|---:|---:|---|
| Capacity × 0.2 | 9,436 | 3,399 | Must lose more than allowed |
| Capacity × 0.1 | 18,819 | 3,399 | Must lose more than allowed |
| Capacity × 0.05 | 24,099 | 3,399 | Must lose more than allowed |
| Capacity × 0.5, no overtime | 5,260 | 3,399 | Must lose more than allowed |
| Capacity × 0.4, no overtime | 13,709 | 3,399 | Must lose more than allowed |
| No market opening stock, 95% | 3,219 | 3,399 | San Francisco can reach only 94.97%, even with absolute priority |

**Capacity × 0.2 first came back as `unknown`:** HiGHS stopped without deciding, even without presolve. The test above settles it as truly infeasible. Since the Houston dock change, HiGHS reports it as infeasible directly.

## 8. Conclusion

| Possible reason | Verdict | Evidence |
|---|---|---|
| **Cost incentives** | **Main reason** | Removing the constraint changes nothing. The penalty exceeds the real cost to serve by 18–42 CU per case. It must fall below 0.43 × for any sale to be lost, and below 0.31 × to bind |
| **Dataset: costs vs. prices** | **The root of that incentive** | Unit costs are 4–20% of real prices. Raising them to 80% of price causes lost sales; at 90%, the target binds |
| **Excess capacity** | Supports it, but isn't the cause | Plants average 44% and 60%, and sales are lost only below about 0.40 × capacity. It's what makes serving possible. But plenty of capacity alone wouldn't guarantee service: at low penalties, sales are lost despite that spare capacity |
| **Excess inventory** | **No** | Nothing is left unused above requirements. Halving upstream opening stock loses no sales. Opening stock matters for timing in the first days, because goods made on day 1 can't reach a market until day 3. It isn't a surplus |
| **Formulation error** | **No** | 40 of 40 checks pass, and it binds at exactly 95% when conditions call for it |
| **Formulation design** | **Contributes** | Demand is treated as certain, so there are no surprise shortages. Opening market stock exactly equals day 1 demand, which removes the one forced shortage: without it, lost sales are 4.5–5.0% of each market's demand, and San Francisco can't reach 95% |

**Putting it together:** the plan can serve everyone, it can afford to, and nothing surprises it. The first two come from generous capacity and low unit costs, and the third from the deterministic design. Cost is what decides it, since a low penalty loses sales despite ample capacity.

**A hard target and a high penalty also overlap here.** Both push toward service. The penalty is so strong that the target adds nothing, though the runs show the target is a real backstop if penalties are low: without it, fill falls to 21%.

## Limits of this diagnostic

- **It applies to this deterministic LP.** Layers 6 and 8 add demand uncertainty and outages, where the target may well bind. That hasn't been tested, so this conclusion shouldn't be carried over to them.
- **The 70%, 80% and 90% unit costs are test values I chose, not estimates of NorthStar's real costs.** They raise total cost about threefold, and they keep the plants' relative gap. They show direction, not a realistic plan.
- **Demand and penalty multiples change one thing at a time.** Combined changes could behave differently.
- **Line-hour figures don't include changeovers yet.** Layer 4 will use up some of this spare capacity.

## Questions this raises

These need your decision, and nothing has been changed:

1. **Answered (2026-11-07): keep the base, and add a preset at 70% of price (P4).** At 70% the LP still serves every customer, as section 7 predicted, so the target is still inactive in this deterministic model. It stays the obvious test case for Layer 6. Original question: **Should unit costs stay in the published range?** This is the main finding. I recommend keeping them as the base case, since you approved them, and adding a third preset with unit costs as a share of price. It needs a share you can defend, and no source for one has been checked.
2. **How should the report describe the fill rate?** I recommend saying it doesn't bind in the deterministic LP because of the cost incentive, and that it acts as a backstop, to be retested under uncertainty.
3. **Is the hard target still useful alongside the penalty?** Ruling A1 already softens it in the stochastic layers. I recommend revisiting this at Layer 6, once uncertainty is in the model.
