# Additional Task 1: late delivery and customer churn

**In plain words:** until now, demand not met on its day was lost for good. Now a customer can be served up to **3 days late**, at a price: an immediate **late-delivery penalty**, plus an **expected churn cost** for the chance that a late customer stops buying. Demand not met within 3 days is still lost, with the existing lost-sales penalty.

- **Code:** `src/northstar/lp/model.py` (`add_late_delivery`), `src/northstar/lp/data.py` (`with_late_delivery`), `src/northstar/late_report.py`, `run_late_delivery.py`
- **Results:** `results/late_delivery/`
- **Tests:** `tests/test_late_delivery.py` (22 tests)
- **Decisions:** `decisions.md`, "Additional Task 1"; assumptions M15–M18 in `assumptions.md`

**Headline.** With the option switched off, every earlier result is reproduced exactly (LP 534,614.33, 4b 549,590.30). With it on, late delivery barely moves the plan on base data. The LP falls by 3.57 CU and 4b by 97.17 CU, to 549,493.13. All of the change comes from one place: about 125 cases of Dallas (M3) demand due on day 21 are handed over on day 22 instead. No demand is lost, and nothing earlier in the horizon is late.

**In Layer 5, where trucks come in whole loads and labor is limited, late delivery is used throughout the horizon.** The integrated plan falls from 774,047.62 to **758,574.27 CU (−15,473, −2.0%)**. 3,519 cases (5.2% of demand) are handed over late, almost all by one day. The 182 cases Task 6 lost are now all served. On-time fill is **94.8%**, below 95%: the 95% target now applies to eventual fill, as the brief asked, and eventual fill is 100%. See section 6.

## 1. Audit of the model before this change

| # | Question | Answer |
|---|---|---|
| 1 | Demand | `D_mft`: point forecast by market, family and day, treated as certain |
| 2 | Shipments and lead times | Shipment `y_aft` sent on day t arrives on day t + L (1–2 days). Nothing could arrive after day 21 (rule M4) |
| 3 | Market stock | `I_mft = I_m,f,t−1 + arrivals − D_mft + u_mft`. Markets may hold stock (ruling A7) |
| 4 | Lost sales | `u_mft ≤ D_mft`, lost for good (ruling A8). **No backlog or late-delivery mechanism existed**, so nothing was reused |
| 5 | 95% fill rate | Per market, over the horizon: `Σ u ≤ 5% Σ D` |
| 6 | Lost-sales penalty | `Σ π_mf u_mft`, with π = 1 × the real M5 price |
| 7 | Stochastic scenarios and rolling horizon | **Not built yet** (Layers 6 and 8). The design below carries over: every new variable can take a scenario index later |

All optimization layers (LP, 4a/4b, Layer 5) share this market balance in `lp/model.py`, so the change is made once and every layer inherits it. The siloed baseline (a simulation) is unchanged, by your decision.

## 2. The formulation

**New data** (configurable in `config/data_config.json`, `late_delivery`):

| Symbol | Meaning | Value | Source |
|---|---|---|---|
| `G` | Grace period | 3 days | Brief |
| `p_k` | Late penalty, k days late | 0, 2, 4, 7 CU per case | Brief: **illustrative** (M15) |
| `c_k` | Churn probability, k days late | 0, 2%, 5%, 12% | Brief: **illustrative** (M16) |
| `CLV_mf` | Customer lifetime value per late case | 4 × (π_mf − mean unit cost of f) | Your choice: **synthetic** (M17) |

**New decisions.** `s_mfdk ≥ 0` is market m's demand for family f due on day d, handed over k days late (on day d + k), for k = 0…3. `u_mfd ≥ 0` keeps its meaning: lost for good.

**Demand split.** Every unit is accounted for exactly once:
```
D_mfd = s_mfd0 + s_mfd1 + s_mfd2 + s_mfd3 + u_mfd          for every m, f, d
```

**Market stock.** Customers are served only from stock at the market:
```
I_mft = I_m,f,t−1 + arrivals_mft − Σ_{k=0..3, t−k ≥ 1} s_m,f,t−k,k
```

**What this guarantees:**
- **No early delivery:** k ≥ 0.
- **No more than 3 days late:** k ≤ 3.
- **No delivery without stock:** stock can't go negative, so nothing is handed over before it has arrived.
- **No negative backlog:** outstanding demand is always due minus delivered so far, which is non-negative by construction.
- **Upstream unchanged:** plant and DC balances, lead times, production, capacity, trucks and docks are untouched.

**End of the horizon** (your decision, M18). DC-to-market shipments sent within the horizon may arrive on days 22–24, but only for outstanding demand:
```
Σ_{day ≤ τ} arrivals_after_mf(day)  ≥  Σ deliveries made after day 21 and by day τ     τ = 22, 23, 24
Σ_{days 22–24} arrivals_after_mf     =  Σ deliveries made after day 21                 (nothing dumped)
Σ_f arrivals_after_m(day)           ≤  dock_m                                          (docks still apply)
```
Plant-to-DC shipments keep the day-21 cut-off, so late goods come from real DC stock produced within the horizon.

**Why not the first rule?** The first rule (late deliveries after day 21 must come from stock already at the market) was never used: that stock could always be delivered on day 21, which is sooner and cheaper. It worked out the same as cutting the grace period at day 21, so it was replaced.

**Costs added to the objective:**
```
late-delivery penalty  =  Σ_m,f,d,k  p_k s_mfdk                   (immediate cost of lateness)
expected churn cost    =  Σ_m,f,d,k  c_k CLV_mf s_mfdk            (expected loss of future margin)
lost-sales penalty     =  Σ_m,f,d    π_mf u_mfd                   (unchanged)
```
- **On time** (k = 0) costs nothing extra.
- **Churn** is charged once per late case, only on late cases. Never on on-time cases, and never on lost cases, which already pay the lost-sales penalty.
- **Lost cases** pay only the lost-sales penalty.

**Total cost of one case of demand, by outcome** (CLV at 4 × margin):

| Outcome | Food (CLV ≈ 104) | Household (CLV ≈ 188–196) |
|---|---:|---:|
| On time | 0 | 0 |
| 1 day late | 2 + 2% × 104 ≈ 4.1 | 2 + 2% × 192 ≈ 5.8 |
| 2 days late | 4 + 5% × 104 ≈ 9.2 | 4 + 5% × 192 ≈ 13.6 |
| 3 days late | 7 + 12% × 104 ≈ 19.5 | 7 + 12% × 192 ≈ 30.0 |
| Lost | ≈ 31–32 (price) | ≈ 43–51 (price) |

So, on these numbers, **late is always cheaper than lost**. At 12 × margin, CLV roughly triples, a 3-day-late case costs more than a lost one, and the model would rather lose demand than deliver it 3 days late.

**How CLV moves the objective.** The churn cost is linear in CLV: each extra CU of CLV adds `Σ c_k s_mfdk` to cost, the probability-weighted number of late cases. Higher CLV makes late delivery dearer, so the plan holds more stock or ships sooner to be on time.

**Aggregate proxy, not a customer model.** The model has no customer-level data. The churn cost is an expected cost per late case: what a late case is expected to cost in future margin. It doesn't simulate which customers leave.

## 3. Fill-rate definitions

| Measure | Definition | Used for |
|---|---|---|
| **Eventual fill rate** | Cases delivered within the 3-day grace period ÷ demand = 1 − lost ÷ demand | The 95% constraint, per market over the horizon, unchanged in form |
| **On-time fill rate** | Cases delivered on their due date ÷ demand | Reported |

The constraint keeps its existing form, `Σ u ≤ 5% Σ D`, and with `u` meaning "lost for good" it measures eventual fulfilment. The 95% and the lost-sales penalty are unchanged. When Layer 6 adds scenarios, the same definition applies per scenario, consistent across the deterministic and stochastic models.

## 4. Tight bounds and other knock-on changes

- **Production bounds (Task 5):** a batch can now also serve demand due up to 3 days before it reaches the market, so the "useful demand" window in the need limit starts 3 days earlier. Without this, the tight bound could cut off optimal plans. A unit test checks it.
- **Objectives:** the MILP and Layer 5 rebuild the objective from named cost parts, so the late and churn costs were added there too, and a reconciliation check confirms nothing is dropped.
- **Validators:** with late delivery on, the daily "served + lost = demand" check is replaced by checks on the demand split, no early delivery, the grace period, market stock, backlog shipments and docks after the horizon.

## 5. Results: LP and 4b

**Checks.** 326 of 326 independent checks pass, covering the solver, demand split, no early delivery, grace period, market stock, backlog shipments, docks after the horizon, and recomputing the objective from the plan. The cost parts add up to the objective exactly (`cost_reconciliation.csv`).

**Regression** (`regression.csv`):

| Model | Before | Late delivery off | Late delivery on | Change |
|---|---:|---:|---:|---:|
| Continuous LP | 534,614.33 | 534,614.33 | 534,610.76 | −3.57 |
| 4b MILP | 549,590.30 | 549,590.30 | 549,493.13 | −97.17 |

**Base case** (`base_case.csv`, CU):

| Measure | LP | 4b |
|---|---:|---:|
| Total demand (cases) | 67,985.9 | 67,985.9 |
| On time | 67,972.7 | 67,860.5 |
| 1 / 2 / 3 days late | 13.2 / 0 / 0 | 125.4 / 0 / 0 |
| Lost | 0 | 0 |
| On-time fill rate | 99.98% | 99.82% |
| Eventual fill rate | 100% | 100% |
| Average delay (delivered cases) | 0.0002 days | 0.0018 days |
| Production | 275,235.57 | 275,223.43 |
| Setup / changeover | 0 | 11,690.72 |
| Labor / overtime | 0 | 0 |
| Transportation | 226,044.86 | 225,729.40 |
| Inventory holding | 33,277.66 | 36,166.80 |
| Late-delivery penalty | 26.36 | 250.83 |
| Expected churn | 26.31 | 431.94 |
| Lost sales | 0 | 0 |
| **Total operating cost** | 534,558.09 | 548,810.35 |
| **Total objective** | **534,610.76** | **549,493.13** |

**Where the late cases are.** All late cases are at Dallas (M3), due on day 21 and handed over on day 22: 13.2 cases of F1 in the LP, and 12.1 F1 plus 113.3 F2 in 4b (`fourb/deliveries.csv`, `by_market.csv`, `by_family.csv`). Every other market is 100% on time.

**Why only there, and why it saves money.** Compared with the old 4b, holding falls by 539 CU and transport by 253 CU, while late delivery and churn add 683 CU, a net saving of 97 CU. Serving day-21 demand from a truck that arrives on day 22 means those cases needn't sit at the market at the end of day 21, and the day-21 Dallas dock is less crowded. **This is an end-of-horizon effect, not a sign of how late delivery is used within the plan.** Earlier in the horizon, being on time is always cheaper, because no demand is lost: the 95% target and the real-price penalty already make on-time delivery cheapest.

**When late delivery would beat lost sales.** Only when serving demand on time is impossible or very expensive, which doesn't happen in the LP and 4b, since nothing is lost even without late delivery. It does happen in Layer 5 (section 6), where trucks and labor are limited, and will matter more under uncertain demand.

## 6. Results: Layer 5 (integrated)

Solved with the same settings as Task 6: staged, fixed threads and node limits. Stage B (plan, then truck) reached 762,769.56. Stage C (integrated) started from the better of Stage B and Task 6's saved plan, which was Stage B, and reached **758,574.27**, with a **5.6% gap** (bound 715,756.45) after 25,000 nodes (`layer5_solver.csv`). All 389 checks pass, across all plans, including the independent Layer 5 validator on the saved plan (`plans/integrated_late.json`).

**A guaranteed improvement, despite the gaps.** Task 6's plan is feasible in the new model unchanged, with every case served on time, at exactly 774,047.62. So the best late-delivery plan can never cost more than Task 6's. The size of the saving is less certain, because neither plan is proven optimal (gaps of 5.6% and 7.2%).

| Measure | Task 6 (late off) | Late delivery on | Change |
|---|---:|---:|---:|
| On time (cases) | 67,803.8 | 64,467.0 | −3,336.7 |
| 1 / 2 / 3 days late | 0 / 0 / 0 | 3,470.7 / 48.2 / 0 | |
| Lost | 182.1 | 0 | −182.1 |
| On-time fill rate | 99.73% | 94.82% | −4.9 pts |
| Eventual fill rate | 99.73% | 100% | |
| Average delay | 0 | 0.052 days | |
| Production | 273,215.99 | 274,675.74 | +1,459.75 |
| Setup / changeover | 5,532.85 | 6,263.52 | +730.67 |
| Labor / overtime | 126,880.82 | 127,200.56 | +319.74 |
| Transportation | 264,132.56 | 257,237.66 | −6,894.90 |
| Inventory holding | 98,591.75 | 77,046.90 | −21,544.85 |
| Late-delivery penalty | 0 | 7,134.05 | +7,134.05 |
| Expected churn | 0 | 9,015.09 | +9,015.09 |
| Lost sales | 5,692.90 | 0 | −5,692.90 |
| **Total operating cost** | 768,353.97 | 742,424.39 | −25,929.58 |
| **Total objective** | **774,047.62** | **758,574.27** | **−15,473.35** |

**By market** (`layer5/by_market.csv`):

| Market | Late cases | On-time fill |
|---|---:|---:|
| M1 Chicago | 487.5 | 96.6% |
| M2 Detroit | 143.2 | 99.0% |
| M3 Dallas | 920.6 | 92.1% |
| M4 Houston | 1,226.8 | **80.0%** |
| M5 Milwaukee | 740.8 | 96.6% |

**By family:** F1 2,526.7 late (on time 95.0%), F2 992.2 late (on time 94.3%). **By due day:** late cases fall on 15 of the 21 due days, from day 2 to day 21. Days 8, 10, 20 and 6 carry the most (`layer5/late_by_due_day.csv`).

**Why Layer 5 uses it and the LP and 4b don't.** The cost changes are measured; the reason is an interpretation, not tested separately. In Layer 5 trucks travel in whole loads and labor is limited, so it pays to let a day's demand wait one day and ride a fuller truck, rather than holding extra stock at the market to be ready on time. The money comes from **holding (−21.5k) and transport (−6.9k)**, and from no longer losing 182 cases (−5.7k), against 16.1k of late penalty and churn. Houston (M4), the smallest market, takes the most delay. A plausible reason is that its small daily demand fills a truck least easily.

**Flag for your review: on-time service.** As the brief specified, the 95% target now applies to eventual fill. The plan's overall on-time fill is 94.8%, and Houston's is 80%. If on-time service should also have a floor, that is a modelling decision for you, and isn't added here.

## 7. Sensitivity on 4b (one change at a time)

(`sensitivity_4b.csv`; every case solved to optimality.)

| Case | Objective | On-time fill | Late cases | Lost | Late penalty | Expected churn |
|---|---:|---:|---:|---:|---:|---:|
| Base settings | 549,493.13 | 99.82% | 125.4 | 0 | 250.83 | 431.94 |
| Late penalties × 0.5 | 549,306.76 | 99.16% | 567.8 | 0 | 567.81 | 1,583.54 |
| Late penalties × 2 | 549,590.30 | 100% | 0 | 0 | 0 | 0 |
| Churn probabilities × 0.5 | 549,082.80 | 99.16% | 567.8 | 0 | 1,135.61 | 791.77 |
| Churn probabilities × 2 | 549,590.30 | 100% | 0 | 0 | 0 | 0 |
| CLV 12 × margin (illustrative) | 549,590.30 | 100% | 0 | 0 | 0 | 0 |

**What it shows.**
- **A switch, not a slope.** The day-21 saving is worth only a few CU per case. Once lateness costs more than that (penalty × 2, churn × 2 or CLV × 3), late delivery disappears and the plan is exactly the old 4b at 549,590.30. At half price, late cases rise to 568, still all at the end of the horizon.
- **Churn is the bigger lever.** Halving churn saves more than halving penalties (549,082.80 vs 549,306.76), because for household goods the expected churn per late case is larger than the penalty.
- **Lost sales never appear**, in any case.

## 8. Known limitations

1. **Penalties, churn probabilities and CLV are illustrative** (M15–M17), not market data. CLV is an aggregate proxy, 4 × the contribution margin per case, not a customer-level model.
2. **End-of-horizon effect.** The only late deliveries are day-21 demand served on day 22. Backlog shipments after day 21 pay transport and dock limits, but the fleet after the horizon isn't checked, and that demand isn't followed into a next planning period. A rolling horizon is where this should be handled properly.
3. **Layer 5 isn't proven optimal** (5.6% gap, against Task 6's 7.2%). The saving is guaranteed to be non-negative, but its exact size isn't.
4. **No on-time floor.** On-time fill can fall below 95% (Layer 5: 94.8%, Houston 80%), as the brief's eventual-fill definition allows.
5. **Deterministic demand.** The real value of late delivery, absorbing forecast errors, only shows up once Layer 6 adds scenarios. On certain demand, on time is nearly always cheapest.
6. **The siloed baseline is unchanged** by your decision, so its costs exclude late delivery.
7. **Churn is charged per late case**, with no memory: a customer who is late twice is charged twice, independently.

## 9. Readiness for the 14-day rolling-horizon experiment

The implementation is ready in structure: the grace period, penalties, churn and the terminal rule are all configuration, built once in the shared model core and used by every layer. What a rolling horizon will still need, and which this task deliberately does not build:
- **Carrying backlog between windows:** demand outstanding at the end of one window (and the backlog shipments in transit) must become opening data for the next, rather than being closed off after the horizon as now.
- **Deciding the terminal rule per window**, since the end-of-horizon effect in section 5 will repeat at every window boundary.
- **Layer 5 solve time:** about an hour per solve, so a rolling run of many 14-day windows will need shorter node limits per window, or warm starts carried from one window to the next.

The 21-day horizon is unchanged, and the 14-day rolling-horizon work hasn't been started.
