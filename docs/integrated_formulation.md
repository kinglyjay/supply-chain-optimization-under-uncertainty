# Task 6 / Layer 5: integrated workforce and transportation MILP

**In plain words:** Task 5's model decided what each factory makes and when it switches products. This layer adds **who works** (which shifts open and how many workers each gets) and **how goods travel** (whole truck trips, the 18-truck fleet, and premium trucks hired for a day). Everything is decided together, in one model.

- **Code:** `src/northstar/integrated/`, run with `run_integrated.py`
- **Results:** `results/integrated/` (start with `summary.md`)
- **Tests:** `tests/test_integrated.py`
- **Deck source:** slide 4, "Workforce and trucks", in `deck_formulation.md`

**Main result:** with workers and whole trucks in the model, the plan costs **774,048 CU**, 41% more than 4b (549,590), mainly for labor (110,800) and truck trips (232,356). **Planning everything together is 24,557 CU (3.1%) cheaper than planning production first and arranging trucks afterwards,** and 11,151 CU (1.4%) cheaper than taking 4b's plan and fitting workers and trucks around it. To fill trucks within the 18-truck fleet, the integrated plan holds 2.6 times as much stock as 4b and switches products half as often.

**Not proven optimal.** The solver proved the best possible plan costs at least 718,256, so the reported plan is within 7.2% of optimal. An earlier exploratory run (not saved, slightly different settings) found a plan at about 753,600, so better plans exist. Closing this gap is Week 9's tuning work.

| Base case | Total cost (CU) | What it includes |
|---|---:|---|
| Continuous LP | 534,614 | Trucks costed per case, no labor |
| 4b MILP | 549,590 | + changeovers |
| **Integrated (Layer 5)** | **774,048** | + workers, overtime, whole truck trips, fleet limit |


## 1. Decisions behind this model

You decided these on 2026-11-07, before any code was written (`decisions.md`, T1–T5):

| ID | Question | Decision |
|---|---|---|
| T1 | How workers become capacity (ruling A3) | **Labor-hours rule.** The line runs only while a crew of 12 is present, so a shift with W workers can run the line for at most 8 × W / 12 hours. Workers are paid for the whole shift |
| T2 | Where workers are assigned | **The plant, which is its one line.** Crews make whichever family the line is on, so each worker-hour is counted once. Changeovers need the crew too |
| T3 | Premium trucks | **600 per truck per day on top of the trip cost.** At most 3 a day |
| T4 | Lane-specific trip limits | **None beyond the docks** |
| T5 | Choosing between equally cheap shift plans | **Tie-break of 0.01 CU per open shift-day.** Not a real cost; reported separately |

Rules carried over from earlier decisions:
- Overtime only on a day with an open shift (ruling A4), at most 4 hours, with a full crew, paid at 1.5 × the wage × 12.
- A truck on a lane with lead time L is out for 2L days: there and back.
- **Whole trips replace the per-case share of trip cost (F6),** so trucking isn't paid twice. The model refuses to build if both are switched on.
- Both capacity limits apply (rulings A9, A10): the line's machine hours from C, and the hours that open shifts can staff.

## 2. What's new: sets, data and decisions

**Sets.** `k ∈ K = {1, 2, 3}` shifts.

**Data**

| Symbol | Meaning | Value | Source |
|---|---|---|---|
| `G_pk` | Shift length | 8 hours | `labor.shift_hours` (L1) |
| `ρ_p` | Crew needed while the line runs | 12 | `labor.crew_size` (L2) |
| `W_pk` | Most workers on a shift | 16, 16, 14 | `labor.max_workers` (L2) |
| `r^reg_p` | Wage | 25 CU per worker-hour | `labor.regular_rate` (L3) |
| `r_p` | Overtime cost per line hour | 37.5 × 12 = 450 CU | `labor.overtime_rate` × crew (L4) |
| `Ō_p` | Overtime cap | 4 hours a day | `labor.overtime_cap_hours_per_day` (L5) |
| `α_pkt` | Shift may open | 1 every day | `labor.available_mask` |
| `κ` | Truck capacity | 1,000 cases | `fleet.truck_capacity_cases` (F1) |
| `N̄` | Owned trucks | 18 | `fleet.fleet_size_trucks` (F2) |
| `ē`, `θ` | Premium trucks: limit and cost | 3 a day, 600 CU each | `fleet` (F3) |
| `c^trip_a` | Cost of one trip on lane `a` | 150 + 2.50 per road mile | `lanes.cost_per_trip` (F4) |
| `c^u_a` | Handling per case | 0.25 CU | `lanes.cost_per_case` (F5) |

**Decisions added**

| Symbol | Python | Meaning | Type |
|---|---|---|---|
| `σ_pkt` | `shift_open` | Shift k is open at plant p on day t | 0/1 |
| `ω_pkt` | `workers` | Workers on that shift | Whole number |
| `r_pkt` | `run_hours` | Hours the line runs during that shift | ≥ 0 |
| `o_pt` | `overtime` | Overtime line hours (already in the LP) | ≥ 0 |
| `n_at` | `trips` | Trucks sent on lane a on day t | Whole number |
| `e_t` | `extra_trucks` | Premium trucks hired on day t | Whole number |

## 3. The model

Everything from Task 5's model 4b stays (`milp_formulation.md`, section 5), including the balances, storage, docks, fill rate, ending stock, line states, changeovers and machine hours. Write the line's running hours on a day as:

```
R_pt = Σ_f a_pf x_pft + Σ_f≠g Δ_pfg q_pfgt          (making goods + changeovers)
```

**Objective**

```
min   [4b costs, with transport at handling cost c^u_a only]
    + Σ_p,k,t r^reg_p G_pk ω_pkt                    regular labor
    + Σ_a,t c^trip_a n_at                           truck trips
    + θ Σ_t e_t                                     premium trucks
    + 0.01 Σ_p,k,t σ_pkt                            tie-break (T5)
```

**Workforce block**

| Row | Equation | Meaning |
|---|---|---|
| (5.1) | `σ_pkt ≤ α_pkt` | A shift opens only when it's available |
| (5.2) | `ω_pkt ≤ W_pk σ_pkt` | Workers only on open shifts, within the limit: the shift–worker link |
| (5.3) | `R_pt ≤ Σ_k r_pkt + o_pt` | The day's running time is covered by shift hours plus overtime |
| (5.4) | `r_pkt ≤ G_pk σ_pkt` | A shift runs the line for at most its length, and only if it's open |
| (5.5) | `ρ_p r_pkt ≤ G_pk ω_pkt` | **Labor-hours rule:** every running hour needs the whole crew, from that shift's own workers |
| (5.6) | `o_pt ≤ Ō_p σ_p1t` | Overtime only on a day with an open shift (A4), within its cap |
| (5.7) | `σ_p,k+1,t ≤ σ_pkt` | Open shifts in order. Valid because the later shifts are never better; the code checks this before adding the row |
| | `R_pt ≤ H_p + o_pt` | Machine hours from C, unchanged from 4b |

**Why the shift split matters.** An earlier draft summed labor over the whole day. That let a spare worker on shift 1 "cover" hours on shift 2, which nobody can do. Row (5.5) is written shift by shift, and a test confirms that with no workers on shift 2, only shift 1's hours can run.

**Truck block**

| Row | Equation | Meaning |
|---|---|---|
| (5.8) | `Σ_f y_aft ≤ κ n_at` | What's shipped on a lane in a day fits in the trucks sent |
| (5.9) | `Σ_a Σ_{j: j ≤ t ≤ j+2L_a−1} n_aj ≤ N̄ + e_t` | Trucks out on the road on day t, there or back, fit in the fleet plus that day's premium trucks |
| (5.10) | `e_t ≤ ē` | At most 3 premium trucks a day |
| (5.11) | `n_at ≤ ⌈B̄_dest(a) / κ⌉` | No more trucks than the receiving dock could ever unload: a tight bound, not a big-M |

Docks (cases per day) and lead times are unchanged from the LP. There are no other lane limits (T4).

**What isn't double-counted**
- **Labor:** workers belong to the plant, and the plant's one line runs one family at a time, so each worker-hour is paid once and covers whatever runs.
- **Overtime:** overtime line hours are paid at the overtime rate for the full crew, separately from regular shift hours, never both.
- **Transport:** trips are paid per trip, and each case pays only handling.

## 4. How it's solved

The full model is hard: whole truck trips make the relaxation weak, because a part-full truck looks like it costs only its fraction. So it's solved in stages (`src/northstar/integrated/solve.py`):

| Stage | What it solves | Why |
|---|---|---|
| A | Workforce block, with trucks still costed per case (the 4b view) | A good production and staffing plan that already accounts for distance |
| B | A's production, changeovers and staffing fixed; trucks added | A complete, feasible integrated plan made in two steps: plan first, then truck |
| C | Everything free, starting from B's plan | The integrated answer |

Each stage stops at a node limit with fixed threads, so a rerun gives the same plans. Results are saved once (`run_integrated.py --solve`, about 70 minutes, your choice). Every full test run re-checks the saved plans in seconds.

**An early mistake, fixed:** a first version of stage A had no truck costs at all, because the per-case share is off once whole trips exist. It picked a plan that lost 28,883 CU of sales once real trucks were added. Stage A now uses the per-case share.

## 5. Validation

Every test is in `results/test_logs/`.

| Test | What it establishes | Result |
|---|---|---|
| 6 hand examples (part shift, second shift, overtime, whole trucks, batching trucks, premium trucks) | The model gets known answers right | 6 of 6 |
| Separate plan checker: shifts and workers shift by shift, crew present while the line runs, trucks against loads, trucks on the road per day against the fleet, every cost rebuilt | Every saved plan is physically possible and correctly costed | All 222 checks pass on all 5 plans |
| Integrated plan never worse than any other complete plan | The integrated search worked | Passes: 774,048 against 785,198 and 798,605 |
| Both blocks off | Layer 5 gives back 4b exactly | Equal on 4 random small instances, and on the full data (549,590.30) |
| Workforce block with free, unlimited labor | The block is inert when it can't bind | Equal to 4b |
| 20 unit tests, including fault injection | Each check catches the fault it exists for | All pass |

**Mistakes caught along the way.** All were caught by tests or reviews before any result was reported:
- **Labor was first summed over the whole day.** That let a spare worker on shift 1 "cover" shift 2. Writing the first hand example exposed it, and labor is now counted shift by shift.
- **Three test expectations of mine were wrong,** not the model: lost sales keep a problem feasible; a plan could only make 8 cases a day; three 8-hour shifts cap a day at 24 hours.
- **Stage A first had no truck costs at all,** which led to plans that lost sales once real trucks arrived. It now uses the per-case share.
- **The first official Stage C started from the weaker of two plans,** and ended barely better than the 4b-based plan. It now starts from the best complete plan, and a logged check confirms the integrated plan is never worse.
- **Closing-stock value first used each plan's own transport costs,** which undervalued stock in the whole-truck plans. It now uses one rule for all plans.

## 6. Results, base case

**Tables:** `results/integrated/summary.md`. **Schedules** for each plan, including workers per shift, trucks per lane and day, and production, are in `results/integrated/<plan>/`.

### The plans compared

| Plan | Accounting | Total cost | Proven gap |
|---|---|---:|---:|
| Continuous LP | Trucks per case, no labor | 534,614 | Optimal |
| 4b MILP | Trucks per case, no labor | 549,590 | Optimal |
| Workforce only (Stage A) | Labor; trucks per case | 672,667 | 0.25% |
| Trucks only | Whole trucks; no labor | 622,931 | 2.9% |
| 4b's plan, then workers and trucks | Labor and whole trucks | 785,198 | 1.3% |
| Plan first, truck afterwards (Stage B) | Labor and whole trucks | 798,605 | 1.6% |
| **Integrated (Stage C)** | **Labor and whole trucks** | **774,048** | **7.2%** |

The last three are directly comparable: same costs, same constraints, same data.

![Cost by part](../results/integrated/figures/cost_by_part.png)

### Cost by part (CU)

| | 4b | 4b's plan + workers + trucks | Plan, then truck | **Integrated** |
|---|---:|---:|---:|---:|
| Production | 275,211 | 275,211 | 275,195 | 273,216 |
| Handling (per case) | | 31,707 | 31,611 | 31,776 |
| Transport per case incl. truck share | 225,982 | | | |
| Truck trips | | 252,507 | 251,816 | 232,356 |
| Premium trucks | | 2,400 | 3,600 | 0 |
| Regular labor | | 126,200 | 115,000 | 110,800 |
| Overtime | 0 | 2,479 | 5,407 | 16,081 |
| Holding | 36,706 | 65,833 | 74,179 | 98,592 |
| Changeovers | 11,691 | 11,691 | 6,994 | 5,533 |
| Lost sales | 0 | 17,170 | 34,802 | 5,693 |
| Shift tie-break (not a real cost) | | 0.70 | 0.69 | 0.75 |
| **Total** | **549,590** | **785,198** | **798,605** | **774,048** |

### Production, inventory, service, workers and trucks

| Measure | 4b | 4b's plan + workers + trucks | Plan, then truck | **Integrated** |
|---|---:|---:|---:|---:|
| P1 makes F1 / F2 (cases) | 17,428 / 6,847 | 17,428 / 6,847 | 17,155 / 8,398 | 18,945 / 7,991 |
| P2 makes F1 / F2 | 24,923 / 7,556 | 24,923 / 7,556 | 25,196 / 6,005 | 23,224 / 6,412 |
| Changeovers | 32 | 32 | 19 | 15 |
| Average network stock (cases) | 770 | 1,189 | 1,495 | 1,980 |
| Average market stock | 482 | 823 | 916 | 1,261 |
| Lost sales (cases) | 0 | 462 | 886 | 182 |
| Lowest market fill | 100% | | | 98.7% (Houston) |
| Truck trips | | 164 | 159 | 148 |
| How full trucks ran | | 77.3% | 79.5% | 85.9% |
| Premium truck-days | | 4 | 6 | 0 |
| Most trucks on the road in a day | | 20 | 20 | 18 (the whole fleet) |
| Shift-days open | | 70 | 69 | 75 |
| Worker-shifts paid | | 631 | 575 | 554 |
| Average workers per open shift | | 9.0 | 8.3 | 7.4 |
| Overtime hours | 0 | 5.5 | 12.0 | 35.7 |
| Closing-stock value (one rule for all) | 29,769 | 32,084 | 33,820 | 29,769 |

![Inventory by tier](../results/integrated/figures/inventory_by_tier.png)

![Truck loads](../results/integrated/figures/truck_loads.png)

![Workforce](../results/integrated/figures/workforce.png)

![Production schedule](../results/integrated/figures/schedule.png)

### Solver performance

| Plan | Nodes | Seconds | Objective | Proven bound | Gap |
|---|---:|---:|---:|---:|---:|
| Workforce only (Stage A) | 20,000 | 588 | 672,667 | 670,980 | 0.25% |
| Plan, then truck (Stage B) | 10,000 | 1,008 | 798,605 | 786,083 | 1.57% |
| 4b's plan, then workers and trucks | 10,000 | 803 | 785,198 | 775,181 | 1.28% |
| **Integrated (Stage C)** | 25,000 | 1,009 | 774,048 | 718,256 | **7.21%** |
| Trucks only | 10,000 | 409 | 622,931 | 605,037 | 2.87% |

All stopped at their node limit, so none is called optimal. The integrated model's root relaxation (binaries and integers relaxed) is 642,284; the search raised the proven bound to 718,256. The workforce block on its own solves almost to optimality, so **the truck block is what makes the model hard**: a part-full truck looks, in the relaxation, as if it costs only its fraction.

## 7. What the results show

These are my reading of the numbers, for you to judge.

**1. Workers and whole trucks add about 41% to cost,** from 549,590 (4b) to 774,048. On their own, workers add 123,077 (Stage A against 4b), and whole trucks add 73,340 (trucks only against 4b). Together they add 224,457, which is 28,040 more than the sum of the two. **The two blocks interact:** batching goods to fill trucks needs production at particular times, and that costs extra labor and overtime.

**2. Integration pays, by about 1.4–3.1%.** Planning production first and arranging trucks afterwards costs 798,605, and taking 4b's plan and fitting workers and trucks around it costs 785,198. The integrated plan costs 774,048, **at least 11,151 CU cheaper**. And since the integrated plan isn't proven optimal, the true saving could be larger. This is the integration value the project set out to measure.

**3. The fleet of 18 trucks is the binding resource.** The integrated plan uses all 18 trucks on its busiest day and hires no premium trucks. The other complete plans need 20 trucks on some days and hire premium ones. To stay within the fleet, the integrated plan **runs trucks fuller (85.9% against 77–80%) by batching**: fewer, larger shipments.

**4. Batching means more stock and fewer changeovers.** Average stock rises from 770 cases (4b) to 1,980, with market stock up 2.6 times, and holding rises from 36,706 to 98,592 CU. Changeovers fall from 32 to 15, because longer runs of one product fit the batched shipping. The trade-off: holding stock costs about 62,000 CU more than in 4b, and saves on trips, premium trucks and lost sales.

**5. Service drops slightly, by choice.** The integrated plan loses 182 cases (0.27% of demand), mostly at Houston (fill 98.7%) and Dallas (99.3%), where a truck would otherwise run nearly empty. All markets stay well above the 95% target. The plan-then-truck plan loses 886 cases because its production doesn't fit the trucks.

**6. Labor is mostly a cost of running hours.** Under the labor-hours rule (T1), a running hour costs 12 workers × 25 = 300 CU, however the crew is spread over shifts. The integrated plan pays 554 worker-shifts (110,800 CU) and uses 35.7 overtime hours, more than the others, because batching concentrates production. Shifts average 7.4 workers, below the crew of 12, which means partial-length runs, as the rule allows. **The tie-break (T5) didn't fully tidy the schedules,** because the search stopped early. On P1's day 5, for example, shift 1 is open with no workers. This costs 0.01 CU and doesn't affect any result.

**7. Production barely moves.** Total production falls only by the 182 lost cases, and about 1,600 cases of food move from P2 to P1. The big changes are in **when** goods are made and shipped, not where.

## 8. Limits

- **Not proven optimal: a 7.2% gap.** Better plans exist (one near 753,600 was seen in an exploratory run). The comparisons in finding 2 are against plans that are themselves stopped at 1.3–1.6% gaps.
- **Base case only,** by your choice of solve effort. C = 1.5 and the realistic-cost preset weren't run through Layer 5.
- **Labor-hours rule (T1):** workers can make partial-length runs, which is a modelling simplification. No shift-opening cost exists apart from the tie-break.
- **Trucks are costed per trip, one way.** The return leg occupies the truck (2L days) but costs nothing extra. Trucks are owned, so there's no fixed cost for the fleet.
- **Demand is known.** Outages and demand swings arrive in Layer 6, where fuller trucks and leaner staffing may be riskier.


## How the code works

| File | Job |
|---|---|
| `src/northstar/integrated/data.py` | Reads shifts, workers, wages, fleet and trip costs |
| `src/northstar/integrated/model.py` | Builds 4b, then adds the workforce and truck blocks, each switchable |
| `src/northstar/integrated/solve.py` | The staged solve, and fitting workers and trucks around an earlier plan |
| `src/northstar/integrated/validation.py` | Re-checks a plan with separate arithmetic, shift by shift and truck by truck |
| `src/northstar/integrated/results.py` | Tables, measures, and saving and reloading plans |
| `src/northstar/integrated/examples.py` | Six hand-calculated examples |
| `src/northstar/integrated/reporting.py` | Charts and the summary |
| `run_integrated.py` | `--solve` solves and saves; without it, re-checks the saved plans |
| `tests/test_integrated.py` | 20 tests, including fault injection |
