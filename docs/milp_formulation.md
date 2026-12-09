# Layer 4: lot-sizing MILP with setups and sequence-dependent changeovers

**In plain words:** the LP lets a line switch families for free, any number of times a day. This layer takes that away. Layer 4a charges a fee each day a family is made. Layer 4b tracks what each line is set up for, and charges cost and line hours to switch, with different amounts in each direction.

**Everything in the LP stays.** The code builds the validated LP first and adds to it, and tests confirm every LP row is still there, unchanged except for the line-hours row, which gains the lost hours.

- **Results:** `results/milp/` (start with `summary.md`)
- **Code:** `src/northstar/milp/`, run with `run_milp.py`
- **Tests:** `tests/test_milp.py`
- **Deck source:** slide 4 in `deck_formulation.md`

**Updated for the Houston dock change (2026-11-07):** Houston can now unload a full truck a day (1,000 cases, was 563). Every cost below fell by about 108 CU; the plans and findings are unchanged.

**Main result:** with changeovers at 10 case prices (your R9 decision of 2026-11-07), switching is worth doing. The 4b plan makes **32 changeovers**, alternating products almost daily at both plants, and costs only **2.8% more** than the LP. With these costs, the LP's production pattern is close to right.

| Base case, C = 1.75 | Total cost (CU) | Above LP | Setups or changeovers |
|---|---:|---:|---:|
| Continuous LP | 534,614 | | None charged |
| 4a: setup indicators | 707,272 | +32.3% | 27 setups |
| 4b: sequence-dependent changeovers | 549,590 | +2.8% | 32 changeovers |

**Earlier version.** Under the previous R9 rule (1,086 and 7,507 CU at P1), 4b made no changeovers and cost 588,242 CU (+10.0%), with each plant dedicated to one family. That result is kept here as a sensitivity: it returns once changeovers cost 12 times the new values (section 11).

## 1. Decisions for you to review

The task and deck settle most of this model. These are the points they leave open. Each was a default chosen so the work could run, and **the owner approved all seven on 2026-11-07**.

| # | Question | Default used | Why | Alternative |
|---|---|---|---|---|
| D1 | Does a 4a setup take line hours? | No, cost only | `data_dictionary.md` gives `setup_cost` "for Layer 4a" and no setup time. This is also the clean contrast with 4b | Charge the mean changeover time. Run as a sensitivity (section 11) |
| D2 | Does 4a have carry-over? | No: every production day pays again | The deck's 4a is "one setup indicator z", and the task asks for a contrast with the full model | A carry-over variable, which is close to 4b |
| D3 | Does 4b also pay `setup_cost`? | No, only changeover cost | Slide 4's objective has only `c^chg q` | Add a setup charge when a family runs |
| D4 | Must the line end in a given state on day 21? | No, it's free | The deck doesn't set one | Require return to the initial state. Free favours the plan slightly |
| D5 | Can a line switch and switch back in one day? | Yes, paying both ways | Slide 4's equations allow it, and it's physically possible | Forbid it with `q_fg + q_gf ≤ 1` |
| D6 | Can overtime cover changeover time? | Yes | Slide 4's line-hours row allows it | Limit changeovers to regular hours |
| D7 | Is there one line per plant? | Yes | `production_params` has one line-hours figure per plant, and slide 4 has no line index | Would need new data |

R9 (changeover cost) is now your decision: 10 case prices of the family switched to, scaled by that direction's hours. R8 (changeover times) and R10 (starting setups) are still **Provisional**, with no outside evidence.

## 2. Two formulations, side by side

| | **4a: simple setup indicator** | **4b: sequence-dependent changeovers** |
|---|---|---|
| Question it answers | "Is this family made today?" | "What is the line on, and did it switch?" |
| Binary variables | `z_pft` | `w_pft`, `q_pfgt` |
| Memory of yesterday | None | Yes: the state carries over |
| Making the same family again tomorrow | Pays again | Free |
| Cost depends on | Family only | Direction of the switch |
| Initial setup | Has no effect | Fixes day 1's state, and can cost a changeover |
| Line hours lost | None (D1) | Direction-dependent |
| Both families on one day | Two separate setups, no order | Needs a changeover, in a definite order |
| Data used | `setup_cost` | `changeover_hours`, `changeover_cost`, `initial_setup` |

**The two aren't nested,** so neither is a relaxation of the other. 4a charges every production day, so it can cost more than 4b. Only `LP ≤ 4a` and `LP ≤ 4b` must hold. **So the gap between 4a and 4b isn't "the cost of sequence dependence".** It reflects two different charging rules.

## 3. Sets, parameters and variables

Everything from the LP (`lp_formulation.md`, sections 1–3) still applies. New items:

**Sets.** `f, g ∈ F` families, with exactly 2 (ruling A5). `t ∈ T = {1, …, 21}`. `T⁺ = {1, …, 22}`, where day 22 is the state left after the horizon.

**Parameters**

| Symbol | Meaning | Unit | Source |
|---|---|---|---|
| `S_pf` | Setup cost (4a) | CU per setup | `production_params.setup_cost` (R3) |
| `Δ_pfg` | Changeover time, `f` to `g` | line hours | `changeover.changeover_hours` (R8) |
| `c^chg_pfg` | Changeover cost, `f` to `g` | CU per changeover | `changeover.changeover_cost` (R9) |
| `w⁰_pf` | 1 if the line starts day 1 on `f` | 0/1 | `production_params.initial_setup` (R10) |
| `M_pft`, `M'_pgft` | Production upper bounds | cases | Computed: section 6 |

**Values, base data**

| Plant | `S` F1 | `S` F2 | F1 → F2 hours | F1 → F2 cost | F2 → F1 hours | F2 → F1 cost | Starts on |
|---|---:|---:|---:|---:|---:|---:|---|
| P1 | 5,629.90 | 1,629.70 | 1.50 | 312.51 | 3.00 | 418.16 | F1 |
| P2 | 6,133.80 | 1,728.80 | 1.65 | 312.51 | 3.30 | 418.16 | F2 |

Changeover cost = 10 × the demand-weighted M5 case price of the family switched to (Household 46.87, Food 31.34) × that direction's hours ÷ the mean hours of 2.25. Both plants use the same base hours, so their costs match. **The 4a setup cost (R3: 1000 × unit cost) wasn't changed, so 4a now charges far more per setup than 4b charges per changeover.**

**Variables added.** All binary.

| Symbol | Python | Meaning | Exists for | Count |
|---|---|---|---|---:|
| `z_pft` | `setup` | 4a: family `f` may run at plant `p` on day `t` | `p, f, t` | 84 |
| `w_pft` | `line_state` | 4b: line is set up for `f` at the start of day `t` | `p, f, t ∈ T⁺` | 88 |
| `q_pfgt` | `changeover` | 4b: line switches from `f` to `g` during day `t` | `p, f ≠ g, t` | 84 |

## 4. Layer 4a: simple setup indicator

```
min   [LP cost] + Σ_p,f,t S_pf z_pft                          (4a.0)

s.t.  every LP constraint                                     (4a.1)
      x_pft ≤ M_pft z_pft            ∀ p, f, t                (4a.2)
      z_pft ∈ {0, 1}
```

**(4a.2) Link production to the setup.** No setup today means no production today. With a setup, the batch is limited only by `M`. Units: cases ≤ cases × 0/1.

**What 4a doesn't model:** whether a line is configured, the order within a day, or changing between families. It's the usual cost-only lot-sizing indicator. The initial setup has no effect (tested in `test_4a_ignores_the_initial_setup_and_4b_does_not`).

## 5. Layer 4b: sequence-dependent changeovers

```
min   [LP cost] + Σ_p,f≠g,t c^chg_pfg q_pfgt                                     (4b.0)

s.t.  every LP constraint, with (4b.5) in place of the line-hours row            (4b.1)
      w_pf1 = w⁰_pf                                       ∀ p, f                 (4b.2)
      Σ_f w_pft = 1                                       ∀ p, t ∈ T⁺            (4b.3)
      w_pft + Σ_g≠f q_pgft = w_pf,t+1 + Σ_g≠f q_pfgt      ∀ p, f, t              (4b.4)
      Σ_f a_pf x_pft + Σ_f≠g Δ_pfg q_pfgt ≤ H_p + o_pt    ∀ p, t                 (4b.5)
      x_pft ≤ M_pft w_pft + Σ_g≠f M'_pgft q_pgft          ∀ p, f, t              (4b.6)
      w_pft, q_pfgt ∈ {0, 1}
```

| Row | Task item | Meaning | Units |
|---|---|---|---|
| (4b.2) | Initial setup conditions | Day 1's state is given, not chosen | 0/1 |
| (4b.3) | Conflicting setups | Each line is set up for exactly one family at the start of each day: never both, never neither | 0/1 |
| (4b.4) | Transitions | Being on `f` or switching into `f` must equal ending on `f` or switching out of `f` | 0/1 |
| (4b.5) | Changeover time in hours | Goods and changeovers share the line hours, and paid overtime may extend them | line hours |
| (4b.6) | Link production to setup | A family runs only if the line starts on it or switches into it | cases |

**Difference from slide 4:** (4b.6) uses a smaller coefficient on `q`, because a line that switched into `f` has already lost `Δ` hours. Slide 4 has one `M` for both. This changes no feasible plan.

### What the state rows allow

With two families, a line starting on `s`, with `o` the other family, has exactly three legal days. The rows (4b.3) and (4b.4) reject everything else:

| Switches today | Ends on | May make | Why |
|---|---|---|---|
| None | `s` | `s` | Staying is free |
| `s → o` | `o` | `s` then `o` | One changeover |
| `s → o` and `o → s` | `s` | `s`, `o`, then `s` again | Round trip, paying both (D5) |
| `o → s` alone | Impossible | | (4b.4) for `s` gives `1 + 1 = w_next + 0`, so `w_next = 2`, which isn't binary. The line can't enter the family it's already on |

**Tested:** `logic_table.csv` fixes all 32 combinations of start, switches and end state in the real model. The model allows exactly these 6 legal days (3 per starting state), and allows making exactly the listed families.

**Why two families are safe (ruling A5):** with 3 or more, these rows could allow a cycle of changeovers among families the line isn't on. With 2, every switch involves the family the line is on. The code refuses 3 or more families rather than give wrong answers.

### Consequence of day-long periods

A day holds a sequence, but the model doesn't time-stamp it. It knows a line made `s` and then `o`, and not when within the day. A changeover must also finish on the day it starts. At 1.5–3.3 hours against 13–19 available, that's a small simplification.

## 6. Tight production bounds instead of an arbitrary big-M

`M` is the smaller of two limits, computed for each plant, family and day.

**Capacity limit:** the most the line can make in a day, with all overtime, after any changeover into the family.
```
(H_p + Ō_p − Δ_pgf) / a_pf        (with Δ = 0 for M, and Δ_pgf for M')
```

**Need limit:** the most that can still serve a purpose. `ℓ_pn` is the shortest travel time from plant `p` to node `n`.
```
R_pft = Σ_m Σ_τ ≥ t+ℓ_pm  D_mfτ  +  Σ_n: t+ℓ_pn ≤ 21  E_nf
```
```
M_pft = min{ (H_p + Ō_p)/a_pf , R_pft }        M'_pgft = min{ (H_p + Ō_p − Δ_pgf)/a_pf , R_pft }
```

**Why the need limit removes no optimal plan.** Cases made on day `t` can only leave the network by serving demand they can reach, which is at most the first term, or by sitting in stock on day 21. Stock up to target is at most the second term. Any further case ends as stock above target. Deleting it, with its transport and holding, keeps every constraint satisfied, because it only reduces production hours, stock and receipts, and it never raises cost. So at least one optimal plan respects `R`, and this is an optimality argument, not a feasibility one. **It relies on non-negative costs**, and would need rechecking if a later layer added a credit for ending stock.

**Example, last day:** nothing ships on day 21, and plants have no ending-stock target, so `R = 0` and `M = 0`. The model doesn't need a setup variable to rule out useless day 21 production.

All values are in `results/milp/tight_bounds.csv`. The comparison with an arbitrary constant is in section 10.

## 7. Dimensional check

| Equation | Left side | Right side |
|---|---|---|
| (4a.0), (4b.0) added terms | (CU/setup)(0/1) = CU | Added to CU |
| (4a.2), (4b.6) | cases | (cases)(0/1) |
| (4b.3), (4b.4), (4b.2) | 0/1 counts | 0/1 counts |
| (4b.5) | (hours/case)(cases) + (hours)(0/1) = hours | hours |

## 8. How each task requirement is met

| Requirement | Where |
|---|---|
| Binary setup variables | `z` in 4a, `w` in 4b |
| Binary changeover variables | `q` |
| Production linked to active setups | (4a.2), (4b.6) |
| Line configured per family and day | `w`, (4b.3) |
| Transitions between families | (4b.4) |
| Sequence-dependent time and cost | `Δ_pfg`, `c^chg_pfg`, each direction separate |
| Changeover time in production hours | (4b.5) |
| Initial setup | (4b.2) |
| No impossible or conflicting setups | (4b.3), (4b.4), and the logic table |
| Inventory balance and all LP constraints | (4a.1), (4b.1), reused and tested |
| Tight bounds, not arbitrary big-M | Section 6 |
| Setup indicator vs. full formulation | Section 2 |

## 9. Validation

Every test below is in `results/test_logs/`, with its conditions, expected and obtained values.

| Test | What it establishes | Result |
|---|---|---|
| 10 hand examples | The model gets known answers right | 10 of 10 |
| One-day logic table | The state rows allow what a real line can do, and nothing else | 32 of 32 |
| Enumeration on small instances: one LP per possible schedule, with no binaries | HiGHS finds the true best schedule | 13 of 13 instances, up to 1,024 schedules each |
| Separate plan checker: walks each line from its initial setup, and recalculates hours and cost | Plans are physically possible and correctly costed | All checks pass on every plan, 1,233 in all |
| Block switched off: zero setup cost, or zero changeover cost and time | The MILP gives back the validated LP | Both give 534,614.33 exactly |
| Decisions fixed, then re-solved | The continuous part of each plan is optimal | Same objective |
| Three kinds of M | Tightening removes no optimal plan | Same objective for all |
| Three repeats | Results don't depend on solver timing | Same objective each time |
| 45 unit tests, including fault injection | Each check can catch the fault it exists for | All pass |

**The hand examples are in `results/milp/hand_examples.csv`, with their workings.**

**A hand answer I got wrong.** H10 was first written as 204, and the solver gave 194. Checking by hand showed the solver was right: I'd missed making A on days 1 and 2, then switching to B late on day 2, which leaves only 10 cases waiting one day. The working was corrected to 180 + 4 + 10 = 194. Enumeration uses no formulation rows, and it also supports the model on instances like this.

**Solver settings.** HiGHS 1.15.1 through Pyomo, relative gap 0.001% (about 6 CU here), 6 threads, 60,000-node limit. Every case in this document proved optimality within that gap, so no reported plan is a stopped one. The gap means a reported cost can sit up to about 6 CU above the true optimum, and two plans a few CU apart aren't meaningfully different.

## 10. Tight bounds against an arbitrary big-M

Base case, same solver settings. Root gap is the distance from the relaxation with binaries relaxed to the optimum.

| Model | M | Root relaxation | Root gap | Nodes | Seconds |
|---|---|---:|---:|---:|---:|
| 4a | Tight: capacity and need | 620,988 | 12.2% | 1,489 | 34.0 |
| 4a | Capacity only | 615,707 | 12.9% | 1,774 | 33.7 |
| 4a | Arbitrary constant 100,000 | 537,367 | 24.0% | 2,008 | 36.3 |
| 4b | Tight: capacity and need | 535,802 | 2.5% | 5 | 1.7 |
| 4b | Capacity only | 534,952 | 2.7% | 22 | 3.3 |
| 4b | Arbitrary constant 100,000 | 534,626 | 2.7% | 49 | 3.9 |

**Reading:**
- All six reach the same optimum, so tightening removes no optimal plan.
- Tight M halves 4a's root gap against the arbitrary constant.
- **Solve time barely changes, and I wouldn't claim a speed gain.** HiGHS's presolve tightens big-M coefficients by itself. For 4b with cheap changeovers, every version solves in a few seconds.
- The need limit binds on 13 of the 84 values of `M`, late in the horizon. Capacity binds on the other 71.

Tight M is still the right choice. It costs nothing, doesn't rely on a particular solver's presolve, and gives a stronger starting bound.

**An early run misled me.** One timing probe, sharing the machine with other work, showed capacity-only M stalling on 4a at a 0.88% gap. It didn't reproduce on a clean run with fixed threads, so it isn't reported as a result.

## 11. Results

**Tables:** all of these, and more, are in `results/milp/summary.md`. **Schedules:** each case has its own folder, with `line_schedule.csv`, `production_schedule.csv`, `shipment_schedule.csv` and `inventory_trajectories.csv`.

### Total cost, base case

| Cost (CU) | LP | 4a | 4b |
|---|---:|---:|---:|
| Production | 275,236 | 265,636 | 275,211 |
| Transport | 226,045 | 282,746 | 225,982 |
| Holding | 33,334 | 44,815 | 36,706 |
| Setups or changeovers | 0 | 113,806 | 11,691 |
| Overtime | 0 | 269 | 0 |
| Shortage | 0 | 0 | 0 |
| **Total** | **534,614** | **707,272** | **549,590** |

Every market reaches a 100% fill rate in all three.

![Cost by part](../results/milp/figures/cost_by_part.png)

### Production, changeovers, capacity and inventory, base case

| Measure | LP | 4a | 4b |
|---|---:|---:|---:|
| P1 makes F1 (cases) | 17,459 | 37,452 | 17,428 |
| P1 makes F2 | 6,440 | 1,656 | 6,847 |
| P2 makes F1 | 24,891 | 4,899 | 24,923 |
| P2 makes F2 | 7,963 | 12,747 | 7,556 |
| Paid setups | | 27 | |
| Changeovers | | | 32 |
| Plant-family-days with production | 69 | 27 | 67 |
| Plant-days making both families | 34 | 1 | 32 |
| Hours lost to changeovers | 0 | 0 | 75.6 |
| Line use, both plants | 52.1% | 50.9% | 63.3% |
| Line use, P1 / P2 | 43.7% / 59.7% | 67.7% / 35.7% | 55.8% / 70.1% |
| Plant-days at or above regular hours | 3 | 7 | 7 |
| Overtime hours | 0 | 0.60 | 0 |
| Average network stock (cases) | 671 | 1,011 | 770 |

**Total production is the same in all three,** 42,351 F1 and 14,403 F2. With no lost sales and the same ending targets, the models change where and when goods are made, not how many.

**The 4b schedule.** P1 switches every day from day 4 to day 20 except day 16 (16 changeovers). P2 switches on day 3 and every day from 5 to 18, then on day 20 (16 changeovers). No line ever switches and returns on the same day. The full day-by-day schedule is in `results/milp/base/changeovers/line_schedule.csv`.

![Production schedule, base](../results/milp/figures/schedule_base.png)

![Line state](../results/milp/figures/line_state.png)

![Production by plant and family](../results/milp/figures/production_by_plant_family.png)

![Inventory by tier](../results/milp/figures/inventory_by_tier.png)

### Solver effort, base case

| Model | Binaries | Continuous | Constraints | Median seconds (3 repeats) | Gap at finish | Nodes |
|---|---:|---:|---:|---:|---:|---:|
| LP | 0 | 1,260 | 1,027 | 0.12 | | |
| 4a | 84 | 1,260 | 1,111 | 34.0 | 0.0008% | 1,489 |
| 4b | 172 | 1,260 | 1,243 | 1.6 | 0.0004% | 5 |

Times are for this machine, and vary between runs. **4a is now much harder than 4b,** because 4b's relaxation is very close to its optimum (root gap 2.5%). The hardest case was 4a on the realistic preset (249 s), followed by 4b at 4 times the changeover cost (155 s).

### Other capacity levels and the realistic-cost preset

| Case | Model | Total cost | Above LP | Setups | Changeovers | Overtime hours | Average stock | Seconds |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| C = 1.5 | LP | 537,624 | | | | 0.13 | 745 | 0.11 |
| | 4a | 714,388 | +32.9% | 27 | | 14.38 | 973 | 41.8 |
| | 4b | 555,808 | +3.4% | | 30 | 1.97 | 796 | 6.8 |
| C = 2.0 | LP | 533,981 | | | | 0 | 680 | 0.11 |
| | 4a | 705,629 | +32.1% | 27 | | 0 | 1,089 | 108.6 |
| | 4b | 547,444 | +2.5% | | 34 | 0 | 692 | 1.3 |
| Realistic costs | LP | 488,711 | | | | 0 | 1,030 | 0.11 |
| | 4a | 498,796 | +2.1% | 24 | | 0 | 3,626 | 311.0 |
| | 4b | 492,773 | +0.8% | | 6 | 0 | 4,249 | 27.9 |

**The realistic preset now has the same changeover costs as the base case,** because both use 10 case prices. The only differences are cheaper holding (25% a year of price) and 4a's setup cost.

![Production schedule, realistic costs](../results/milp/figures/schedule_realistic.png)

### How expensive must a changeover be before plants stop switching?

4b, base data. Changeover cost is scaled, and changeover time stays as in R8.

| Multiple of the base cost | P1 F1→F2 / F2→F1 (CU) | Changeovers | Total cost |
|---:|---:|---:|---:|
| 0 | 0 / 0 | 39 | 536,814 |
| 0.5 | 156 / 209 | 36 | 543,486 |
| 1 (your choice) | 313 / 418 | 32 | 549,590 |
| 2 | 625 / 836 | 25 | 560,437 |
| 4 | 1,250 / 1,673 | 15 | 574,826 |
| 8 | 2,500 / 3,345 | 1 | 586,761 |
| 12 | 3,750 / 5,018 | 0 | 588,242 |
| 18 | 5,625 / 7,527 | 0 | 588,242 |

![Changeover cost sweep](../results/milp/figures/changeover_cost_sweep.png)

### Starting setups, final state and setup time

| Data | Case | Changeovers | Total cost |
|---|---|---:|---:|
| Base | As assumed: P1 on F1, P2 on F2 | 32 | 549,590 |
| Base | Swapped: P1 on F2, P2 on F1 | 32 | 549,241 |
| Base | Both on F1 | 33 | 549,351 |
| Base | Both on F2 | 33 | 549,562 |
| Base | As assumed, must end where it started | 32 | 549,590 |
| Realistic | As assumed | 6 | 492,773 |
| Realistic | Swapped | 7 | 492,800 |
| Realistic | Both on F1 | 7 | 492,829 |
| Realistic | Both on F2 | 6 | 492,746 |
| Realistic | As assumed, must end where it started | 6 | 492,980 |

**Setup time in 4a (D1).** Charging each setup the mean changeover time into that family raises 4a from 707,272 to 718,388 CU (+1.6%), with 28 setups rather than 27.

### The LP's plan, once changeovers are charged

| | LP plan when charged | Setups or changeovers | This model's own plan | Saving |
|---|---:|---:|---:|---:|
| 4a | 797,826 | 69 setups | 707,272 | 90,553 (11.3%) |
| 4b | 552,632 | 35 changeovers, 11.74 overtime hours | 549,590 | 3,042 (0.55%) |

Here the LP's production is kept, and shipments may still re-optimize.

## 12. What the results show

These are my reading of the numbers, for you to judge.

**1. At 10 case prices, switching pays.** The plan makes 32 changeovers in 21 days, alternating products almost daily, and costs only 2.8% more than the LP. Each plant makes almost exactly what the LP had it make (P1 17,428 F1 against the LP's 17,459, for example). So with changeovers this cheap, the LP's plan was nearly right, and the main cost is the changeovers themselves.

**2. Where the extra 14,976 CU goes.**

| Change from LP to 4b | CU |
|---|---:|
| Changeovers paid | +11,691 |
| Holding | +3,372 |
| Production | −24 |
| Transport | −63 |
| **Total** | **+14,976** |

Holding rises because batches grow a little: average stock goes from 671 to 770 cases. Routes barely change.

**3. Changeovers now use real capacity.** They take 75.6 line hours, raising line use from 52.1% to 63.3%. At C = 1.5, capacity starts to bind: the plan drops to 30 changeovers and buys 2 hours of overtime. Even so, capacity has only a small effect on the cost.

**4. Holding cost decides how often to switch.** The base case and the realistic preset have identical changeover costs, but the base plan switches 32 times and the realistic plan 6. When holding is expensive (base), it's cheaper to switch daily than to store a batch. When holding is cheap (realistic), the plan builds stock (4,249 cases on average) and switches rarely. This is the classic lot-sizing trade-off: setup cost against holding cost.

**5. The earlier "dedicated plants" result needs changeovers about 12 times dearer.** Between 8 and 12 times the base cost, the plan stops switching, and each plant makes one family again (588,242 CU, the old result exactly). So the earlier finding still holds, but only under the old, unsourced cost scale.

**6. The starting state hardly matters now:** 549,241–549,590 CU (0.06%) across the four starting setups, because a switch is cheap. Requiring each line to end where it started changes nothing in the base case.

**7. Planning with the LP and fixing it afterwards is nearly as good here.** The LP's production plan, charged for its 35 changeovers, costs only 0.55% more than 4b's own plan. Under the old R9 that gap was 15.2%. So how much integrated lot-sizing is worth depends on the changeover cost.

**8. 4a and 4b now use very different cost scales.** 4a still charges R3's setup cost (5,630 CU for Food at P1), while a 4b changeover costs 313–418 CU. So 4a's +32.3% now mostly reflects R3 being 13–18 times dearer than R9, as well as its lack of carry-over. You decided on 2026-11-07 to leave R3 as it is, so read 4a only as the simple formulation the task asked for, not as a cost comparable with 4b.

**9. The model got easier to solve.** Cheap changeovers bring the relaxation within 2.5% of the optimum, and 4b solves in about 2 seconds.

## 13. Limits of this model

- **R8 and R10 are still provisional,** with no outside evidence. R9 is your decision, but the multiple of 10 has no outside source either.
- **Transport is still cost per case, assuming full trucks.** Layer 5's whole truck trips could change routes.
- **No workers yet.** Regular labor cost and shifts arrive in Layer 5, so idle line hours are free here.
- **Demand is known.** Daily switching may look different once outages and scenarios arrive, in Layer 6.
- **Horizon effects.** Stock runs down at the start and rebuilds at the end, as in the LP. Nothing made on day 21 is useful, and a free final state slightly favours the plan (D4).
- **Within-day timing isn't modelled** (section 5).
- **Two families only** (ruling A5).

## 14. How the code works

| File | Job, in plain words |
|---|---|
| `src/northstar/milp/data.py` | Reads setup and changeover numbers, using the same tables and preset as the LP |
| `src/northstar/milp/bounds.py` | Works out the tight production limits |
| `src/northstar/milp/model.py` | Builds the LP, then adds the setup block in Pyomo |
| `src/northstar/milp/solver.py` | Runs HiGHS and reports status, bound, gap, nodes and time |
| `src/northstar/milp/results.py` | Copies the answer into tables, and measures them |
| `src/northstar/milp/validation.py` | Re-checks a plan by walking each line through the days, without using the model's equations |
| `src/northstar/milp/examples.py` | Hand examples, the logic table and enumeration |
| `src/northstar/milp/reporting.py` | Draws the charts |
| `run_milp.py` | Runs everything in order, and stops if a validation test fails |
| `tests/test_milp.py` | Confirms the model's logic, and that each check can catch a fault |
