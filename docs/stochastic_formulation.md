# Task 7 (Layer 6): two-stage stochastic optimization

**In plain words:** until now every model planned for one forecast, as if the future were certain. This layer plans for **30 possible futures at once**. Some decisions have to be made before anyone knows which future happens: how many shifts to open, how many workers to commit and which regular trucks to book. Everything else adapts once the future is known. The model picks the commitments that are cheapest **on average over all 30 futures**, knowing it can react afterwards.

- **Code:** `src/northstar/stochastic/` (`scenarios.py`, `model.py`, `solve.py`, `validation.py`, `results.py`, `reporting.py`, `examples.py`), `run_stochastic.py`, `tools/probe_stochastic.py`
- **Results:** `results/stochastic/`
- **Decisions:** `decisions.md`, "Task 7" (S1–S4), and the earlier rulings A1, A2 and A12
- **Status:** solved. Run 1 used CPLEX on the 12-core machine on 2026-11-09, without the group plans (`results/stochastic/run1_no_groups/`). All 9,597 checks passed there, and 9,599 when re-checked on the main machine. Task 8's group plans then found a slightly better stochastic plan (below).

## Results (run 1, CPLEX, 30 scenarios)

| Value | Result | Proven range | Solve |
|---|---:|---|---|
| **EV** (average month) | 712,404.61 | floor 705,794.37 | 30 min, gap 0.93% |
| **EEV** (EV plan on the 30 scenarios) | 723,536.20 | floor 722,857.29 | 30 recourse solves, near-exact |
| **SP** (stochastic plan, 30-scenario search) | 723,536.20 | floor 700,876.92 (best floor 707,028.24, from WS) | 2 h, started from the EEV plan, found nothing cheaper |
| **WS** (perfect information) | 713,841.01 | floor 707,028.24 | 30 solves of 10 min |
| **VSS** = EEV − SP | 0 at run 1's plans | **0 to 16,508 (0–2.3% of EEV)** | |
| **EVPI** = SP − WS | **9,695 (1.3% of SP)** | 0 to 16,508 | |

**The improved SP plan (from Task 8).** Task 8's group method produced a stage-1 plan costing **722,962.78** on average over the same 30 scenarios: 573.41 less than run 1's SP plan. That's a valid stochastic plan (scored on all 30), so the best SP plan found is now 722,962.78. With it:
- **VSS ≈ 573 (0.08%).** Not proven positive: EEV's floor (722,857) is 106 below the new plan.
- **EVPI ≈ 9,122 (1.3%).**
- **The upper limit doesn't move:** VSS ≤ 16,508, so 2.3% at most.

**How the ranges are proven.** WS can never exceed SP, so WS's floor (707,028) is also a floor for SP, and it's higher than SP's own (700,877). And VSS and EVPI can never be negative (WS ≤ SP ≤ EEV). So VSS ∈ [0, EEV − 707,028] and EVPI ∈ [0, SP − 707,028].

**What it means.**
1. **Planning for uncertainty is worth little here: at most 2.3%, and probably close to 0.** The average-month plan already holds up well, because recourse absorbs the shocks cheaply. Late delivery handles demand peaks, and premium trucks and overtime handle outages. The stage-1 commitments (65 shift-days, 595 worker-shifts, 116 booked trips) work about as well for every scenario as anything else found.
2. **A perfect forecast would be worth about 9,100–9,700 (1.3%) on average, and at most 16,508.** Any forecasting or monitoring project costing more than that can't pay for itself on cost grounds.
3. **The real cost of uncertainty sits in the recourse:**
   - premium trucks: 21,293 on average (35.5 premium truck-days);
   - late delivery and churn: 7,240 (1,548 late cases);
   - overtime: 6,069;
   - lost sales: only 877 (28 cases).
   
   Against perfect information, the plan spends more on premium trucks, overtime, holding and late delivery, and less on regular trips.
4. **Whole trucks matter a lot.** Re-solving each scenario's recourse with whole extra trips and premium trucks raises the plan's cost from 723,536 to **775,962 (+52,426, +7.2%)**, with a proven floor of 768,294. Continuous short-notice trucking (S1) understates recourse cost considerably. Simple rounding is far worse (+208,899, breaking the premium limit in every scenario), so the re-solve is the figure to use. On whole trucks, VSS is 12, effectively zero, the same conclusion.

**Cost of the stochastic plan, averaged over the 30 scenarios** (CU):

| Part | EEV/SP plan | Perfect information |
|---|---:|---:|
| Production | 272,757 | 272,875 |
| Changeovers | 8,242 | 7,415 |
| Regular labor | 119,000 | 116,487 |
| Overtime | 6,069 | 4,200 |
| Handling | 31,731 | 31,745 |
| Truck trips | 197,338 | 201,189 |
| Premium trucks | 21,293 | 19,080 |
| Holding | 58,989 | 56,872 |
| Late delivery + churn | 7,240 | 3,977 |
| Lost sales | 877 | 0 |
| **Total** | **723,536** | **713,841** |

Figures: `results/stochastic/run1_no_groups/figures/` (values with ranges, cost per scenario, cost by part).

## 1. Uncertainty: the scenarios

The 30 scenarios were generated in Task 1 and are read unchanged, so every layer uses the same draws (`data/final/demand_scenarios.csv`, `disruptions.csv`).

| Source | How it's modelled | Assumption |
|---|---|---|
| Demand fluctuation | Each market, family and day: forecast × lognormal error | M5-based forecast (Task 1) |
| Forecast error growing with the horizon | Error spread rises steadily from day 1 to day 21, **σ₂₁/σ₁ = 1.25** | **Imposed** to meet the brief (D10). Real M5 fits are 1.087–1.091; not an M5 finding |
| Plant outages | One outage of **2–4 days** in every 5th scenario (6 of 30), at P1 or P2, plant hours × 0 | B5, O1–O5. Total outage probability 20% (O1) |
| Probabilities | **1/30** each, summing to 1 | D12 (sampled scenarios). Checked on every run |

Figures: `results/stochastic/figures/demand_scenarios.png` (the 30 demand paths, with the band widening over the horizon), `error_growth.png`, `outages.png`. Every scenario's totals and outage are in `scenario_summary.csv`.

**Checks run on every plain run** (`checks_all.csv`, group "Scenarios"): probabilities sum to 1 and are all positive; 30 scenarios; every outage lasts 2–4 days, lies inside days 1–21, at most one per scenario; outage probability 20%; hours fall to zero; error spread grows every day and ends at 1.25 × day 1; the scenario forecast is exactly the demand every earlier layer used; scenarios cover only the 21 planning days, never history; no negative demand.

## 2. The scenario tree and when information arrives

```
                 root (stage 1, day 0)
         shifts, workers, regular truck bookings
       /        |         |        ...        \
   leaf 1    leaf 2    leaf 3      ...      leaf 30      (stage 2)
  p = 1/30  p = 1/30  p = 1/30             p = 1/30
```

- **At the root (day 0)** only the forecast is known. The stage-1 plan is chosen here, once.
- **Then all uncertainty is revealed at once, before day 1 runs:** the demand on all 21 days and any outage (ruling A12). Each leaf is one scenario, with its own stage-2 plan.
- `results/stochastic/scenario_tree.csv` lists the nodes, parents, probabilities and what is known at each.

**Why two stages, and what it costs.** Revealing the whole 21 days at once means the stage-2 plan "sees" late demand early, which a real planner can't. The two-stage cost is therefore **optimistic** (A12), and it is reported as such. A multi-stage tree, with information arriving day by day, would grow to many thousands of nodes. The rolling-horizon simulator planned for Week 11 tests plans under day-by-day information instead.

## 3. Which decisions belong in which stage

| Stage 1: before uncertainty (the same in every scenario) | Why it must be fixed in advance |
|---|---|
| **Shift openings** σ_pkt | Shift patterns are published to staff ahead of time |
| **Workers per shift** ω_pkt (whole numbers) | Workforce commitments: workers are rostered and paid whether or not the line runs, including during an outage |
| **Regular truck trips booked** b_at (whole numbers) | Regular fleet capacity is scheduled ahead with carriers and drivers (S2). Booked trips are paid whether used or not |

| Stage 2: after uncertainty (one plan per scenario) | Why it can wait |
|---|---|
| Production x, stock I, shipments y | Adjusted daily to actual demand and plant status |
| **Changeovers** (line state w, switches q) | Ruling A2: a changeover fixed in advance could fall on an outage day with no hours |
| Line run hours per shift r, **overtime** o (recourse) | Overtime is called at short notice, within the open shifts (A4) |
| **Extra truck trips** e_at and **premium trucks** h_t (recourse) | Short-notice capacity: only premium trucks, at 600 per truck-day on top of the trip cost |
| Lost sales u, late deliveries s, 95% shortfall z | Outcomes of the plan in each scenario |

The brief lists setups as stage 1, "changeovers where committed in advance". Under ruling A2 nothing about the changeover plan is committed in advance, so the line-state plan is stage 2. A tested alternative (changeover plan in stage 1) was no easier to solve and would reverse A2, so it wasn't adopted (section 7).

## 4. The formulation

**Sets and data** are those of Layer 5 (`integrated_formulation.md`), plus scenarios ω ∈ Ω with probability p_ω, demand D_mfdω and plant-hours fraction φ_ptω (1, or 0 on an outage day).

**Stage-1 variables (root):** σ_pkt ∈ {0,1}, ω_pkt ∈ ℤ₊, b_at ∈ ℤ₊.

**Each scenario ω has its own copy of every Layer 5 variable**, including its own copy of the stage-1 variables, σ_pktω, ω_pktω, b_atω. Each scenario's constraints are Layer 5's, with four changes:

1. **Trucks.** Trips sent = booked + extra: n_atω = b_atω + e_atω, with e_atω ≥ 0 continuous (S1). Booked trucks on the road fit the owned fleet: Σ_{busy} b_aj ≤ N̄. Extra trips fit the premium trucks hired: Σ_{busy} e_ajω ≤ h_tω ≤ ē. Loads fit trips: Σ_f y_aftω ≤ κ n_atω.
2. **Outages.** On a day with φ_ptω < 1: production hours + changeover hours ≤ φ_ptω H_p + o_ptω, and o_ptω ≤ φ_ptω ō_p.
3. **Soft 95% target (A1, S3).** z_mω ≥ Σ_{f,t} u_mftω − (1 − β_m) Σ_{f,t} D_mftω, z ≥ 0, priced at 1 × the market's demand-weighted price π̄_m.
4. **Scenario cost.** C_ω = Layer 5's cost (production, changeovers, labor, overtime, handling, trips, premium trucks, holding, late delivery, churn, lost sales, shift tie-break) + Σ_m π̄_m z_mω.

**Nonanticipativity.** Every scenario's stage-1 copy equals the root:

```
σ_pktω = σ_pkt,   ω_pktω = ω_pkt,   b_atω = b_at        for every scenario ω and every index
```

Two scenarios share the same information history (the root) when stage 1 is decided, so their stage-1 decisions must be identical. These constraints enforce exactly that. Without them, each scenario would pick its own stage 1, which is the wait-and-see problem, not a plan anyone could follow.

**Objective (SP):**

```
min  Σ_ω p_ω C_ω
```

This is the extensive form: all 30 scenarios in one model, linked only through nonanticipativity. It is **not** 30 copies optimized separately. The 30 copies are optimized together, and the shared stage 1 must work in all of them.

**In code:** `stochastic/model.py`. `build_scenario` builds one scenario's Layer 5 copy with the four changes. `build_sp` adds the root variables and the `nonanticipativity` constraints, and weights each scenario's `cost_total` by its probability.

## 5. The five values

| Value | Definition | Computed by |
|---|---|---|
| **SP** | min Σ_ω p_ω C_ω with one shared stage 1 | `solve_sp`: the extensive form |
| **EV** | The same model for one "average" scenario: mean demand, and expected plant hours (1 − outage probability on each day) | `solve_ev` |
| **EEV** | The EV plan's stage 1 fixed, each scenario's stage 2 re-optimized, then weighted by probability | `evaluate` |
| **WS** | Each scenario solved alone with its own stage 1 (perfect foresight), then weighted | `wait_and_see` |
| **VSS** | EEV − SP | |
| **EVPI** | SP − WS | |

They always satisfy **WS ≤ SP ≤ EEV**: perfect information can't cost more than planning without it, and the best plan for all scenarios can't do worse than the EV plan, which is one of the plans SP could choose. The code makes the second one hold for the reported plans: SP starts from the EV plan with its EEV recourse, and keeps that plan if the search finds nothing cheaper.

**Proven ranges.** Every solve stops at a gap or a time limit, so each value comes with a proven lower bound, and VSS and EVPI are reported as ranges:

```
VSS  ∈ [EEV_lower − SP,  EEV − SP_lower]
EVPI ∈ [SP_lower − WS,   SP − WS_lower]
```

If a range straddles zero, the data don't prove the value is positive, and the report says so.

## 6. Economic meaning of VSS and EVPI

- **VSS (value of the stochastic solution)** is what NorthStar saves, on average, by planning with the uncertainty in view instead of planning for the average day and reacting afterwards. It's the price of ignoring uncertainty. A large VSS says the average-day plan commits too little, or in the wrong places: for example, too few workers for high-demand scenarios, or staff on days an outage may wipe out, so its recourse (overtime, premium trucks, lost sales) is expensive. A small VSS says the deterministic plan was already robust, and the extra modelling effort buys little.
- **EVPI (expected value of perfect information)** is the most NorthStar should pay for a perfect forecast: better forecasting, earlier demand signals, or outage prediction such as condition monitoring. Even a perfect forecast can only save EVPI on average, so any forecasting project that costs more isn't worth it on cost grounds. A small EVPI says recourse (overtime, premium trucks, late delivery) already absorbs most of the uncertainty cheaply.
- **Read together:** VSS is the value of using the information NorthStar has well; EVPI is the value of information it doesn't have. If VSS is large and EVPI small, the stochastic model captures most of what can be gained. If EVPI is large, the remaining risk is worth reducing at its source.
- **Caveat:** both are measured against the two-stage model, whose recourse sees all 21 days at once (A12). The true value of perfect information day by day is smaller, and is tested later with the rolling-horizon simulator.

## 7. Solving: why the full model needs another solver

The size grows 30-fold: one scenario has about 3,600 variables, and the 30-scenario extensive form 108,000 (98,900 constraints). Probes on this machine with HiGHS (`tools/probe_stochastic.py`, 12 cores, 6 GB):

| Design tested | EV problem | 5 scenarios | 30 scenarios (25 min limit) |
|---|---|---|---|
| **Owner's design (S1–S4)** | 8.0% gap, 2,000 nodes, 206 s | 8.4% gap, 300 nodes | 13.4% gap, still at the root |
| Fixed crew roster (same every day) | 1.5% gap | 7.0% gap | 8.9% gap, still at the root |
| Changeover plan in stage 1 (would reverse A2) | 0.9% gap | 6.9% gap | 26.2% gap, still at the root |

At 30 scenarios HiGHS never finished its first step in any design. Gaps that size would swamp VSS and EVPI, so the owner chose to run the approved design on **CPLEX** (free academic licence) on another machine. HiGHS stays the solver for every earlier layer, so their logged results are unchanged. The solver is a setting (`config/data_config.json`, `stochastic.engine`); the model is the same.

**CPLEX probe** (other machine, 12 cores, 16 GB, 30 minutes per solve; `results/stochastic/probe.csv`):

| Problem | Best plan | Proven floor | Gap | Nodes |
|---|---:|---:|---:|---:|
| EV problem | 712,404.61 | 705,846.96 | 0.9% | 996,030 |
| 5 scenarios | 717,319.60 | 695,669.13 | 3.0% | 15,106 |
| 30 scenarios | 1,075,548.11 | 694,388.70 | 35.4% | 0 (still at the root) |

CPLEX is far stronger than HiGHS on one or five scenarios, but the 30-scenario extensive form still never left its root. So the full run uses **group plans** (owner's decision S5), a form of sample-average approximation:

1. Solve 3 small stochastic programs of 5 scenarios each. They are fixed in the config before any run, by a rule: each group has one outage scenario and one normal scenario from each quarter of total demand. Each group's scenarios get equal weight, so its outage scenario has 20% weight, as in the full set. A check confirms the rule on every run.
2. **Score each group's commitments on all 30 scenarios,** with stage 1 fixed and each scenario's recourse solved on its own. That is the easy kind of solve, and it gives the plan's true expected cost.
3. Start the 30-scenario search (4 hours) from the best-scoring plan. The best plan found is the SP plan.

**Why this gives a valid answer.** A scored group plan is a plan anyone could follow, and its cost is measured on all 30 scenarios, not just its 5. The true SP optimum can only be cheaper. So **EEV's lower bound minus the SP plan's cost is a proven minimum VSS**, whatever the remaining gaps. The 30-scenario problem's proven floor still bounds how much more could be gained. `group_plans.csv` lists each group, its small-problem result, and its score on all 30.

| Group | Outage scenario | Normal scenarios (quietest → busiest quarter) |
|---|---|---|
| 1 | 25: P1 down days 11–13, busiest month | 27, 18, 14, 22 |
| 2 | 10: P2 down days 1–3 | 17, 4, 12, 11 |
| 3 | 15: P1 down days 5–8 | 3, 24, 13, 16 |

Whole booked trucks also turned out to matter for cost, not only for speed: relaxing them lowered the EV cost from at least 696k (proven bound) to 671k, so continuous booking would understate trucking by at least 3.7%. That's why booked trips stay whole (S2), and only short-notice extra trips are continuous (S1).

## 8. How it is checked

Every plan is checked with separate arithmetic, never the model's equations (`stochastic/validation.py`):

- **Per scenario:** all Layer 5 checks that still apply (balances, demand split, line-state walk, capacity, workforce and labor hours). Plus: booked trips whole; trips = booked + extra; loads fit trips; booked trucks fit the fleet; extra trips fit premium trucks within the daily limit; production and overtime fit the reduced hours on outage days; the 95% shortfall recomputed from lost sales and priced; the scenario total rebuilt from every part.
- **Across scenarios:** stage-1 decisions identical in every scenario, and equal to the reported plan (nonanticipativity); the expected cost equals Σ p × scenario cost; probabilities sum to 1; WS ≤ SP ≤ EEV within the proven ranges.
- **Truck rounding, two ways.** Continuous extra trips (S1) can be spread thinly: in a short pipeline test on real data, the recourse used about 0.2 of a truck on each of 78–90 lane-days, and fractional premium trucks near the daily limit. So two measures are reported:
  - **Simple rounding** (`truck_rounding.csv`, `truck_rounding_summary.csv`): each extra trip rounded up, and premium trucks raised to carry them. This is an upper estimate, and may break the premium limit.
  - **Whole-truck re-evaluation** (`whole_truck_check` in the config, on by default): the final SP and EEV stage-1 plans are fixed, and each scenario's recourse is re-solved with whole extra trips and premium trucks. This gives each plan's cost with real trucks, and **VSS on whole trucks** alongside VSS on the continuous model. A hand-worked unit test checks it: 137.6 continuous against 156 with whole trucks.
- **Feasibility of every scenario** (Week 10 milestone): each scenario's model solves with whole numbers relaxed, on every plain run. Full integer feasibility follows from the wait-and-see solves.
- **Unit tests:** 25 in `tests/test_stochastic.py`. They cover the hand examples, nonanticipativity (including that switching it off turns SP into WS), the one-scenario model reproducing Layer 5, outages, the soft 95% target, rounding, whole trucks, save and reload, the real scenario set and the solver switch.
- **Hand examples** (`stochastic/examples.py`, worked out before solving), on the tiny network:

| Example | EV | EEV | WS | SP | VSS | EVPI |
|---|---:|---:|---:|---:|---:|---:|
| S1: demand 1 or 7 cases; workers fixed in advance | 32 | 47 | 36 | 40 | 7 | 4 |
| S2: possible outage on day 2; which day to staff | 32 | 52 | 34 | 36 | 16 | 2 |

S2 shows the classic trap: the EV problem sees half a day of lost capacity, still plenty, so it staffs the risky day. When the outage comes, those wages are wasted and the demand is lost. The stochastic plan staffs the safe day and pays a little holding cost instead.

## 9. Limitations

1. **Two-stage, so optimistic** (A12): stage 2 sees all 21 days at once.
2. **30 sampled scenarios, equal weights** (D12): VSS and EVPI carry sampling error. Out-of-sample testing is planned for Week 13.
3. **Error growth is imposed** (1.25, D10), and outage probability and lengths are assumed (O1–O5), with no outage history.
4. **Extra trips are continuous** (S1), which can understate short-notice trucking. The whole-truck re-evaluation measures how much for the SP and EEV plans. WS and EVPI are on the continuous model only, because a whole-truck WS would mean 30 full Layer 5 solves.
5. **Solver limits:** values are reported with proven ranges, not as proven optima.
6. **SP is a good plan, not a proven optimum:** it's the best of the group plans and the 30-scenario search. VSS is therefore reported as a proven minimum, plus the most that could possibly be gained beyond it.
