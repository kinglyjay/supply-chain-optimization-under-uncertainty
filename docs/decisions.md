# Decision log

Decisions made by the project owner. Parameter values and data assumptions are in `assumptions.md`. The deck's original equations are in `deck_formulation.md`.

**Status:** the rulings below are accepted. Their exact equations, as built, are in `specification.md` (written 2026-11-08 for the owner's review; once approved it is frozen, and changes are logged here first).

## Formulation rulings

| ID | Problem in the deck | Ruling | Changes the deck's model? |
|---|---|---|---|
| A1 | A hard fill-rate limit can make a scenario infeasible, despite the notes saying lost sales keep every scenario feasible | Keep the target, but make it a soft penalty in the stochastic layers | **Yes** |
| A2 | With q fixed in stage 1, a scheduled changeover needs hours that don't exist during an outage | Changeovers adjust within each scenario instead of being fixed in stage 1 | **Yes** |
| A3 | Capacity is `GΣσ + o` and never uses ω, so ω = ρσ at any optimum | Tie capacity to workers, since the plan treats workers per shift as a real decision | **Yes** |
| A4 | `o ≤ Ō` allows overtime with no shift open | Allow overtime only on open shifts | Yes |
| A5 | Changeover cycles can satisfy the flow constraints without leaving the carried-over family | No action: this can't happen with 2 families. It would need revisiting with 3 or more | No |
| A6 | No `u ≤ D`, so unmet demand can create free stock | Add `u ≤ D` | Yes |
| A7 | Slide 3 and the plan have stock at plants and DCs only; slide 4 has stock at every node | Allow market stock, because arrivals can exceed realized demand and a rolling plan would otherwise be infeasible. **Goes against slide 3 and the plan, so it's logged as a deviation** | Yes |
| A8 | "Backlog or lost sales" | Lost sales, matching slide 4 | No |
| A9, A10 | `H_pt`, `GΣσ` and C × demand define capacity in competing ways | Apply both limits: C sets line availability through `H`, and shifts staff it | Yes |
| A11 | Layer 1 isn't written out | Capacity from `H` plus capped overtime, with per-unit transport only | Defines it |
| A12 | Recourse sees later demand in the same scenario | Keep two-stage, report its cost as optimistic, and test plans out of sample | No |

A1, A2 and A3 change the deck's model the most. The instructor may need to be told about them; the owner has not yet confirmed this.

## Method rulings

| Topic | Ruling |
|---|---|
| Fleet sensitivity | Use LP re-solves where they apply, and MILP re-solves with a changed `N̄` for fleet size, because with trips fixed the fleet limit gives no useful dual |
| Stochastic fallback step 2 | "Simplify the scenario tree" means merging similar scenarios. The model stays two-stage, where nonanticipativity means one stage 1 plan shared across scenarios |
| Citations | Gruson et al. (2018) is primary, credited with Eq. (35) and the C values. Trigeiro et al. (1989) is cited for the concept only. See `references.md` |
| Forecast trend | No trend term: it failed a pass rule fixed in advance on training data. See `assumptions.md`, finding 3 |
| Layer 4 changeovers | If few appear at C = 1.75, report that as a finding and add C = 1.5 as the comparison |
| Workload and roles | 10–15 hours a week is total project effort. The owner decides modelling, mathematical review and interpretation. Claude assists with implementation, data, code, testing and documentation, and makes no independent modelling decisions |
| Demand source | M5 history, with documented forecast-error scenarios. Other operational parameters are synthetic and documented |

## Layer 1 decisions needed

See `lp_formulation.md`. These decisions are applied in the current LP.

**Decided by the owner:**

| Topic | Decision |
|---|---|
| Transport cost | Add truck cost per case (trip cost ÷ truck capacity). Revises ruling A11's per-unit-only transport |
| Market stock | Markets may hold stock, with `u ≤ D` |
| Overtime | Paid overtime is allowed, up to the cap |
| Dock limits | Included. The limits are a project assumption (2 × mean daily flow) |
| Day 1 supply | Option B: opening market stock, replacing the provisional opening pipeline |
| Ending stock | Required at DCs and markets on day 21, to prepare for day 22. DC stock alone can't reach a market by day 22 |
| Daily market stock | No daily requirement. Markets may hold stock when it's worthwhile |
| Defaults Q7–Q13 | Kept: point forecast, C = 1.75, published costs with the realistic preset as a comparison, free in-transit holding, no shipments arriving after day 21, same-day use of goods, and fill rate per market over 21 days |
| Documents | Assumption register with a validation reason for every assumption, and a separate Excel model |

## Layer 2

Task 3 said to use the validated LP, which was taken as sign-off on the Layer 1 base case. Results are in `duality.md`.

## Layer 3

| Topic | Decision |
|---|---|
| TORA or MATLAB | The owner says the course requires neither, and suggested MATLAB. So this check is optional, not a course requirement |
| MATLAB method | The Optimization Toolbox isn't installed, so `linprog` isn't available. The benchmark uses a separate revised simplex written in MATLAB, and uses `linprog` automatically if the toolbox is installed later |
| Instance size | Left to Claude: 1 plant, 1 DC, 2 markets, 1 family, 6 days |

## Layer 4

Task 5 set the requirements. These defaults fill points that the task and deck leave open. **Proposed so the work could run; the owner approved all seven on 2026-11-07.** Workings and alternatives are in `milp_formulation.md`, section 1.

| ID | Question | Default used | Status |
|---|---|---|---|
| D1 | Does a 4a setup take line hours? | No, cost only. Setup time was run as a sensitivity | Approved 2026-11-07 |
| D2 | Does 4a have carry-over? | No: every production day pays again | Approved 2026-11-07 |
| D3 | Does 4b also pay `setup_cost`? | No, only changeover cost, as on slide 4 | Approved 2026-11-07 |
| D4 | Must a line end day 21 in a given state? | No. Requiring a return was run as a sensitivity | Approved 2026-11-07 |
| D5 | Can a line switch and return in one day? | Yes, paying both ways, as slide 4 allows. No reported plan among the main cases does it | Approved 2026-11-07 |
| D6 | Can overtime cover changeover time? | Yes, as on slide 4 | Approved 2026-11-07 |
| D7 | Is there one line per plant? | Yes: the data has one line-hours figure per plant | Approved 2026-11-07 |

| Topic | Decision |
|---|---|
| Few changeovers at C = 1.75 | Existing ruling applied: none appeared, so this is reported as a finding and C = 1.5 was added. It also shows none |
| Tight M | The task required it. It leaves the optimum unchanged |
| Solver stopping rule | Gap target 0.001%, node limit 60,000 and fixed threads, so results don't depend on machine speed. No reported plan stopped early |

## R9 changeover cost

| Topic | Decision |
|---|---|
| R9 | **10 case prices** of the family switched to, scaled by that direction's hours (option A, chosen 2026-11-07): 312.51 CU for F1 to F2, 418.16 CU for F2 to F1, at both plants. Replaces the rule scaled from theta x unit cost (1,086 and 7,507 CU at P1). Layer 4 was re-run: 4b now makes 32 changeovers at 549,704 CU |
| R3 (4a setup cost) | **Left unchanged at theta = 1000, by the owner's decision of 2026-11-07.** 4a charges 13-18 times more per setup than 4b per changeover, so 4a and 4b costs aren't comparable |

## Week 5 siloed baseline

| Team | Rule chosen by the owner, 2026-11-07 |
|---|---|
| Factories | Make what was ordered, switching products when needed, up to capacity |
| Markets and DCs | Reorder point, order up to a target |
| Transport | Fixed daily trucks, paid whether full or not |

| Closing-stock value (M14) | **Owner's decision, 2026-11-07.** Every plan reports the value of its day 21 stock as a separate line, valued at the cheapest cost to make each case and move it to where it sits, and a net cost beside its operating cost. Reporting only, never in an objective. The ending service gap is reported separately |

Details W1-W8 were proposed as defaults, and **the owner approved all eight on 2026-11-07**. They're listed in `baseline.md`, section 2, and in the assumption register.

## Task 6: integrated workforce and transportation MILP (Layer 5)

Decided by the owner on 2026-11-07, before any code was written:

| ID | Question | Decision |
|---|---|---|
| T1 | How workers become capacity (ruling A3) | **Labor-hours rule.** The line runs only while a crew of 12 is present, so a shift with W workers can run the line for at most 8 x W / 12 hours. Workers are paid for the whole shift |
| T2 | Where workers are assigned | **The plant, which is its one line.** Crews make whichever family the line is running, so each worker-hour is counted once. Changeovers also need the crew |
| T3 | Premium trucks | **600 per truck per day on top of the normal trip cost**, as on slide 4. Up to 3 a day |
| T4 | Lane-specific trip limits | **None beyond the docks.** Trips are limited by the fleet, premium trucks and receiving docks |
| T5 | Shift choice under the labor-hours rule | **Tie-break of 0.01 CU per open shift-day.** Opening a shift costs nothing by itself, so a first probe opened all 3 shifts daily with 4-5 workers each, at the same cost as fewer, fuller shifts. The tie-break picks the most compact schedule among equally cheap plans. It is reported separately and is not a real cost |

Defaults that follow from the deck and earlier rulings, with no new choice: overtime only on a day with an open shift (A4), capped at 4 hours, with a full crew; a truck is busy for 2L days on a lane with lead time L; whole trips replace the per-case share of trip cost (F6), so trucking isn't paid twice.

## Additional Task 1: late delivery and customer churn

Decided by the owner on 2026-11-08, before the code was written:

| Topic | Decision |
|---|---|
| Name | "Additional Task 1", not Task 7 |
| Grace period and costs | Up to 3 days late. Penalties 0/2/4/7 CU per case; churn probabilities 0/2/5/12%. Illustrative assumptions from the brief, configurable |
| CLV | Synthetic: 4 x contribution margin per case (market price minus mean unit cost), about 104 CU for Food and 188-196 CU for Household. 12 x margin as the sensitivity |
| End of horizon | DC-to-market shipments sent within the horizon may arrive up to 3 days after it, only to serve outstanding demand due in the last days. Replaced an earlier rule (late deliveries backed by day-21 market stock) that turned out never to be used |
| Scope | All layers through the shared model core, switched off by default; sensitivity on 4b |
| Siloed baseline | Unchanged |
| Fill rate | The 95% constraint applies to the eventual fill rate (delivered within the grace period), per market, unchanged in form. On-time fill rate reported separately |
| On-time service floor | None (owner, 2026-11-08, after seeing Layer 5's 94.8% on-time fill and Houston's 80%) |

## Task 7: two-stage stochastic optimization (Layer 6)

Decided by the owner on 2026-11-08, before the code was written (all four recommended options):

| # | Topic | Decision |
|---|---|---|
| S1 | Base model | Layer 5's structure. Stage 1: shift openings, workers, regular truck trips. Stage 2: everything else. Stage-2 truck counts (extra trips, premium trucks) are continuous, still costed per trip; rounding is checked afterwards |
| S2 | Regular trucks | Regular trips per lane and day are booked in stage 1 and paid whether used or not. In stage 2, extra trips can only go on premium trucks (600 per truck-day on top of the trip cost) |
| S3 | A1 penalty size | Each case of shortfall below a market's 95% target costs 1 x the market's price, on top of the lost-sales penalty |
| S4 | Late delivery | On, as in Additional Task 1. The 95% target counts eventual fill |

**S5 (owner, 2026-11-08, after the CPLEX probe):** the 30-scenario problem stayed stuck at its root on CPLEX too (35% gap, 0 nodes in 30 minutes), while 1 and 5 scenarios solved to 0.9% and 3%. So the full run adds **3 group plans**: 3 small stochastic programs of 5 scenarios each, every group with one outage scenario and one normal scenario from each demand quarter, fixed in the config before any run. Each group's commitments are scored on all 30 scenarios, and the best scored plan starts the 30-scenario search, which now has 4 hours. The best plan found is the SP plan, and EEV's lower bound minus its cost is a proven minimum VSS. The owner judged a defensible "at least X" sufficient, since later tasks don't need an exact VSS, and chose 3 groups over 1 or 6.

Reporting addition (2026-11-08, no model change): S1 said rounding of the continuous truck recourse would be checked afterwards. A pipeline test showed simple rounding can be crude (extra trips spread thinly over many lane-days), so the final SP and EEV plans are also re-evaluated with whole extra trips and premium trucks, and VSS is reported on that basis as well (`whole_truck_check` in the config).

Defaults that follow from earlier rulings, with no new choice: changeovers are stage 2 (A2); the model is two-stage, with all uncertainty revealed before day 1, and its cost reported as optimistic (A12); 30 scenarios with probability 1/30 (B6, D12), with 20 as the first fallback; outages from Task 1's data (O1-O5).

## Task 8: CVaR-based risk-averse optimization (Layer 7)

Decided by the owner on 2026-11-09, before the code was written (all recommended options):

| # | Topic | Decision |
|---|---|---|
| C1 | Method | The group method, extended. For each λ > 0, Task 7's 3 groups are solved as small CVaR problems, and each new plan is scored on all 30 scenarios. The pool also holds Task 7's EEV, group and SP plans. The best for each λ is chosen, with a proven lower bound over all plans |
| C2 | Time limits | Group solves 20 minutes; scoring 1 minute per scenario |
| C3 | Cost in CVaR | The full scenario cost, including lost sales, the 95% shortfall penalty, late delivery and churn |
| C4 | Confidence level | 95% for the optimization (as the brief); 90% CVaR also reported for the same plans |

**Parallel solving and the server (owner, 2026-11-09).** Independent solves run side by side, and both runs go on an Ubuntu 20.04 server with 2 × Xeon Gold 5218 (32 cores) and 376 GB of RAM. Settings: 8 solves at a time with 4 threads each; groups 3 at a time (Task 7) or 6 at a time (Task 8). The server's 4 V100 GPUs aren't used, because CPLEX's MILP solver doesn't use GPUs. A unit test confirms parallel and one-at-a-time runs give identical results.

## Task 9: rolling-horizon control and simulation (Layer 8)

Decided by the owner on 2026-11-10, before the code was written (all recommended options):

| # | Topic | Decision |
|---|---|---|
| R1 | Window | 7-day planning window, re-solved every day, 5 minutes per solve, CPLEX. Only day 1 of each plan is carried out |
| R2 | Experiments | One typical realized month: scenario 2, the 12th of the 24 no-outage scenarios by total demand, the lower median. Normal = as is; high = demand x 1.15; low = x 0.85; outage = normal with P1 down on days 8-11; combined = high plus that outage |
| R3 | Information | Each morning the planner knows demand up to yesterday. The forecast for the remaining days is the original forecast x a smoothed ratio of actual to forecast, per market and family (weight 0.3). An outage is known from its first day, with its length. No future demand or future outages are visible |
| R4 | One-shot execution | The one-shot plan (solved once from the forecast) is followed as far as physically possible: no production during an outage, shipments limited to stock on hand and shared proportionally, customers served from what arrives |

Defaults, no new choice: the rolling windows use the soft 95% target (A1, S3, as for every layer under uncertainty), late delivery (Additional Task 1), and the existing ending-stock targets at each window's end. All three policies are scored with one accounting of what was actually done. Customers are served oldest-order-first, within the 3-day grace period. The siloed baseline keeps its approved rules (W1-W8: reorder points from the original forecast, fixed daily trucks, unmet demand lost at once), with labor costed as a full crew for each shift needed to cover its running hours. One realization per experiment. Plan changes: total change in tomorrow's planned production between consecutive solves, plus changeovers added or removed. Research question 6: earlier timings plus a 7/14/21-day horizon sweep of Layer 5 on CPLEX.

**Technical safeguard (2026-11-10, found in testing, reported to the owner).** In the first test, the day-3 window was infeasible. Houston's market (storage 563) already held 249 cases, with 881 more arriving the next day on trucks sent under the previous plan, and demand had come in slightly differently from the forecast. Shipments on the road can't be recalled, so a hard limit met when planned can become impossible. The window model therefore uses elastic limits, the standard rolling-horizon remedy:
- **storage:** may overflow only when unavoidable, at 50 CU per case-day;
- **ending-stock targets:** may fall short at each case's full sales price, more than making and moving it costs, so emptying stock still never pays;
- **dock checks:** those covering only shipments already on the road are skipped.

The physical simulation is unaffected: real overflow is simply held, at holding cost.

## Task 10: dynamic programming, scalability and final report

The owner asked for the task to go ahead directly (2026-11-10). These defaults follow earlier rulings and the deck. **Approved by the owner on 2026-11-10:**

| # | Topic | Default |
|---|---|---|
| P1 | DP node | DC Central (D2), Food (F1): the largest flow, serving M3–M5. K = one P2–D2 trip (863.52); c = P2 unit cost + handling (6.3838); h = D2 holding (4.7983); π = demand-weighted price (30.90); order limit = D2 dock; storage = D2 limit; opening = D2 stock |
| P2 | DP demand | Both: deterministic (forecast) for the DP-vs-MILP check, and stochastic (the 30 scenario values per day, equally likely, days independent) for the policy |
| P3 | DP simplifications | As in the deck's Layer 9: no lead time, lost sales, terminal value 0, 10-case grid (a 20-case grid changes cost by under 1%) |
| P4 | Scalability models | Deterministic dimensions: the 4a lot-sizing MILP (the MILP layer that handles any number of products). Scenarios: the Task 7 two-stage model. HiGHS, 2-minute limit, one solve each |
| P5 | Scalability instances | Horizon 7/14/21/28/42 days (beyond 21, the forecast repeats: synthetic); markets 1–5; products 1–2; plants 1–2; DCs 1–2; scenarios 1/2/3/5/10. The 95% target is off in these instances (computation only) |
| P6 | Final report | Built from result files by `tools/build_final_report.py` (HTML and PDF). References limited to those in `references.md`, plus standard textbook sources added there with their full citations |

## The 14-day case (started 2026-11-10, owner's request: the whole project for a 14-day horizon, Tasks 1 and 2 first)

Defaults, **provisional for the owner's review:**

| # | Topic | Default |
|---|---|---|
| H1 | Data | The first 14 days of the same data and scenarios, not newly generated data. The two cases differ only in horizon, and all 6 outages lie in days 1-14 |
| H2 | Network | The same physical network: line hours, docks, storage, opening stock and ending-stock targets. A plant doesn't shrink because the plan is shorter |
| H3 | End of horizon | Ending-stock targets apply at the end of day 14 |
| H4 | Results | Kept separate in `results/h14/` (`run_h14.py`), so nothing from the 21-day case is overwritten |
| H5 | Rolling horizon (Task 9 on 14 days, owner's request 2026-11-10) | R1-R4 unchanged: 7-day window re-solved every day, cut at day 14 (so the last windows shrink, as days 15-21 did on 21 days), 5 minutes per solve, CPLEX; one-shot plan = Layer 5 for days 1-14. 14 daily solves per experiment. `run_rolling.py --days 14`, results in `results/h14/rolling/`. No scalability sweep: the 7/14/21-day sweep already covers it |
| H6 | Rolling experiments on 14 days | The same realized month, scenario 2, days 1-14, with the same five experiments (the P1 outage on days 8-11 lies inside 14 days). Scenario 2 was the lower median by 21-day demand; by 14-day demand it ranks 14th of 24 (the lower median would be scenario 13). Kept so both horizons face the same days |
| H7 | Task 7-8 candidate groups on 14 days | The approved rule (S5) applied again to 14-day demand: group g = its outage scenario (25, 10, 15, as before; all inside 14 days) plus the g-th quietest normal scenario of each demand quarter, quarters ranked by days 1-14 demand. Groups: 25+27,7,24,8; 10+3,29,2,22; 15+28,14,12,16 (`candidate_groups_h14` in config). On 14-day demand, two of the 21-day groups would no longer meet the rule |
| H8 | Late delivery after day 14 | The approved Additional Task 1 rule unchanged: demand due in the last days may still be delivered up to 3 days late, so up to day 17 (day 24 on 21 days), shipments into markets only |

## Planned: 14-day and 21-day cases (owner, 2026-11-09)

Once the entire model is built (all layers), the whole chain is run as two cases: a **21-day** horizon, as now, and a **14-day** horizon. This is not a separate task now. Every layer is redone for the 14-day case at the end. Details to settle then: how the 14 days are taken from the data, and what changes at the end of the horizon (ending stock, late-delivery backlog, changeover state).

## Project conventions

| Topic | Decision |
|---|---|
| Dates | Start and submission dates are project administration and don't affect the models. The schedule stays in relative weeks (owner, 2026-11-07) |
| Revised simplex | Confirmed as a course requirement (owner, 2026-11-07). Done in Layer 3 |
| HiGHS and interior-point benchmarks | Confirmed as course requirements (owner, 2026-11-07). Done in Layer 3 (`revised_simplex.md`) |
| Rulings A1-A3 | Reconfirmed by the owner, 2026-11-07. A1: missing the 95% target costs a penalty in the stochastic layers; its size is set when Layer 6 starts. A2: changeovers adjust within each scenario. A3: capacity tied to workers, handled in Task 6. The report explains all three as departures from the deck |
| Cost-share preset (P4) | Added, owner's choice of 70% (2026-11-07): unit cost = 70% of each family's real price, plants keep their relative gap, everything else as in the base. LP result: 1,669,606.50 CU, and still 100% fill |

## Still open

- Whether slide 6's "Trigeiro-style" and the slide numbering should be corrected in the deck.
- None of the rulings' parameters: A3's worker conversion was set in Task 6 and A1's penalty size in Task 7 (S3).
