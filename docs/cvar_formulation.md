# Task 8 (Layer 7): CVaR-based risk-averse optimization

**In plain words:** Task 7's stochastic plan minimizes the *average* cost over the 30 futures. A plan that's cheap on average can still be very expensive in a bad month, such as a busy month with a plant outage. This layer adds a price on those bad months: it minimizes **average cost + λ × CVaR**, where CVaR is the average cost of the worst 5% of outcomes. λ = 0 is Task 7's plan; larger λ means more caution. The question is how much average cost NorthStar must give up to make its bad months less bad.

- **Code:** `src/northstar/stochastic/risk.py` (CVaR and VaR, computed directly), `model.py` (`add_cvar`: the Rockafellar–Uryasev formulation), `cvar_report.py` (frontier, choices, bounds, tables), `run_cvar.py`
- **Results:** `results/cvar/`
- **Decisions:** `decisions.md`, "Task 8" (C1–C4)
- **Depends on:** Task 7's saved plans (`results/stochastic/plans`), because Task 7's plans are part of the candidate pool and λ = 0 is Task 7's SP.
- **Status:** solved. Run 1 used CPLEX on the 12-core machine on 2026-11-09 (3 solves at a time, 1.43 hours), on top of Task 7's run 1 (`results/cvar/run1/`). All 81 checks passed there, and again when re-checked on the main machine.

## Results (run 1)

| λ | Chosen plan | Average cost | CVaR 95% | CVaR 90% | Worst month | Expected lost cases (worst month) | Proven floor | Gap |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 0 | λ 0.5, group 2 | 722,962.78 | 792,706.64 | 777,808.45 | 799,497.97 (sc. 25) | 17.9 (536) | 707,028.24 | 2.20% |
| 0.25 | same | 722,962.78 | 792,706.64 | 777,808.45 | 799,497.97 (sc. 25) | 17.9 (536) | 891,525.11 | 3.21% |
| 0.5 | same | 722,962.78 | 792,706.64 | 777,808.45 | 799,497.97 (sc. 25) | 17.9 (536) | 1,076,021.97 | 3.87% |
| 1 | λ 2, group 2 | 723,684.33 | 791,951.99 | 777,617.14 | 797,179.45 (sc. 25) | 19.4 (581) | 1,445,015.71 | 4.66% |
| **2** | λ 1, group 1 | **739,085.68** | **778,841.72** | **773,222.57** | **780,564.99 (sc. 30)** | **0 (0)** | 2,183,003.18 | 4.95% |

The floor and gap are for the objective, average + λ × CVaR₉₅. Fill rates: eventual fill 99.97% expected and 99.2% in the worst month at λ ≤ 0.5; 100% everywhere at λ = 2. On-time fill is 97.4–97.8%.

**The frontier.** 14 candidates: Task 7's EEV and SP plans, and 12 new ones. **Four are non-dominated:**

| Plan | Average | CVaR 95% |
|---|---:|---:|
| λ 0.5, group 2 | 722,963 | 792,707 |
| λ 2, group 2 | 723,684 | 791,952 |
| λ 0.5, group 1 | 730,118 | 789,463 |
| λ 1, group 1 | 739,086 | 778,842 |

The other 10 are dominated: another plan is no worse on both average and CVaR, and better on one. That includes **Task 7's EEV/SP plan** (723,536 / 795,837). It's beaten on both by the λ 0.5 group 2 plan, which is therefore also Task 7's best stochastic plan.

## Managerial interpretation

1. **Risk is moderate.** Bad months (the worst 5%) cost about 10% more than an average month: 792,707 against 722,963. Recourse absorbs most shocks, so no scenario becomes a disaster.
2. **Plant outages cause the tail, not demand.** Every tail month is an outage month: scenario 25 (P1 down days 11–13, the busiest month) and scenario 30 (P2 down days 2–5). Without the outage scenarios, CVaR₉₅ would be 741,667, only 2.6% above average. So **outages add about 7% to the bad-month cost**. Money spent on preventing or shortening breakdowns would cut risk more than better forecasting.
3. **How decisions change as λ rises.** The cautious plan (λ = 2) hedges rather than stockpiles:
   - **shifts:** more open (P1 28 → 33 shift-days, P2 38 → 47) but staffed more thinly (P2 worker-shifts 356 → 338);
   - **trucks:** 5 more booked regular trips (116 → 121);
   - **production:** about 1,500 cases of F1 move from P2 to P1 (P1 F1 17,206 → 18,706; P2 F1 24,668 → 23,186), spreading capacity so a breakdown at either plant hurts less.
   
   The worst month moves from a P1 outage (scenario 25) to a P2 outage (scenario 30), and costs 18,933 less.
4. **Is risk protection worth it?** From λ = 0 to λ = 2:
   - **cost:** +16,123 on average (+2.2%);
   - **CVaR:** −13,865 (−1.7%);
   - **worst month:** −18,933 (−2.4%);
   - **lost sales:** zero in every scenario.
   
   That's about 1.16 of average cost per 1 of tail cost removed, roughly break-even on cost alone. It's worth it if NorthStar values avoiding bad months and never failing customers in a crisis (reputation, contracts) beyond the model's penalties. Mild caution (λ = 1) is nearly free (+722) but barely protects (−755). There's no cheap middle ground.
5. **Limits of protection.** At 90% (the worst 3 months), the cautious plan cuts CVaR by only 0.6% (777,808 → 773,223). The protection targets the very worst outage cases. A breakdown removes real capacity, and planning can only spread its effect, not prevent it.

**About the gap (2.2%–5.0%).** For each λ, no plan, including any never found, can score below the proven floor. The gap rises with λ because the floor's CVaR part assumes each scenario gets its perfect-information cost. A plan that knew the outage in advance would prepare for it perfectly, so that part of the floor is very optimistic in exactly the tail. Most of the gap is therefore a weak floor rather than a weak plan.

Figures: `results/cvar/run1/figures/frontier.png`, `scenario_costs_by_lambda.png`.

## 1. The formulation

For scenario costs C_ω (each scenario's full cost, owner's choice C3: operations plus lost sales, the 95% shortfall penalty, late delivery and churn), probabilities p_ω and confidence level α = 0.95:

```
min   Σ_ω p_ω C_ω  +  λ · CVaR_α
CVaR_α = η + 1/(1 − α) · Σ_ω p_ω v_ω              (Rockafellar–Uryasev)
v_ω ≥ C_ω − η,   v_ω ≥ 0       for every scenario ω
η free                          (the VaR threshold)
```

plus every Task 7 constraint, including nonanticipativity.

**Why it's exact for discrete scenarios.** For fixed costs, the function η + 1/(1−α) Σ p (C − η)⁺ is convex and piecewise linear in η. Its minimum is reached at η = VaR_α, the smallest cost c with P(C ≤ c) ≥ α, and the minimum value is the mean cost over the worst (1 − α) of probability. When the boundary falls inside a scenario, it counts only the part of that scenario's probability needed to fill the tail. No sorting or integer variables are needed: the linear program finds the tail by itself.

**What 95% means with 30 scenarios.** Each scenario has probability 1/30 ≈ 3.3%, so the worst 5% is **1.5 scenarios**:

```
CVaR_95 = (worst scenario's cost + 0.5 × second-worst scenario's cost) / 1.5
```

So CVaR₉₅ here is driven by the one or two dearest scenarios. That's why 90% CVaR (the worst 3 scenarios) is also reported (C4): it's less dependent on a single scenario.

**In code:** `model.add_cvar` adds η (`var_threshold`), the excess variables v (`excess`), their constraints, and the objective `expected_cost + λ · cvar`. `risk.cvar` computes CVaR directly by sorting, as an independent check.

## 2. How it's solved (owner's choices C1, C2)

The 30-scenario model is the one CPLEX couldn't move past its root in Task 7, and CVaR adds 31 variables and 30 constraints to it. So Task 8 extends Task 7's group method:

1. **For each λ in {0.25, 0.5, 1, 2} and each of Task 7's 3 groups,** solve the small 5-scenario problem with the CVaR objective. It starts from Task 7's SP plan and has 20 minutes, 6 at a time on the server. That gives 12 new candidate plans.
2. **Score each candidate on all 30 scenarios** (its stage 1 fixed, each scenario solved on its own, 1 minute each, 8 at a time on the server). That gives each candidate's 30 scenario costs.
3. **Candidate pool:** the 12 new plans, plus Task 7's EEV plan, 3 group plans and SP plan.
4. **For each λ, choose the candidate with the lowest average + λ × CVaR₉₅.**

**Why one scoring serves every λ.** With stage 1 fixed, solving each scenario for its own lowest cost is also best for average + λ·CVaR: CVaR can only rise when any scenario's cost rises, so no scenario should ever be made dearer. So a candidate's 30 costs give its average, CVaR₉₅, CVaR₉₀ and worst case at once, and it can be judged under every λ with no further solving.

**Proven lower bound** (for each λ, over all possible plans, not just the candidates):

```
LB(λ) = max(SP lower bound, Σ p ℓ_ω) + λ · CVaR_α(ℓ)
```

where ℓ_ω is scenario ω's perfect-information lower bound from Task 7's WS solves. It's valid because any plan's average cost ≥ the SP optimum ≥ its proven bound, and each scenario's cost under any plan ≥ ℓ_ω, so its CVaR ≥ CVaR(ℓ). Each λ's result is reported with its gap to this bound.

## 3. What's recorded for each λ (`results/cvar/`)

| File | Contents |
|---|---|
| `cvar_results.csv` | Chosen plan; objective; proven lower bound and gap; **expected cost; CVaR 95% and 90%; VaR 95%; worst scenario cost** and which scenario, and whether it's an outage; CVaR without the outage scenarios; **expected and worst-scenario fill rates and lost sales**; on-time fill; **solver time** for the plan |
| `decisions_by_lambda.csv` | **Production** by plant and family, **transport** (cases shipped plant → DC and DC → market, booked trips, extra trips, premium truck-days), overtime, shift-days and worker-shifts per plant |
| `tail_scenarios.csv` | Which scenarios make up each plan's worst 5%, their costs and share, and their outages |
| `candidates.csv`, `candidate_scenario_costs.csv` | Every candidate's average, CVaR, worst case and **whether it's dominated** (another candidate is no worse on both average and CVaR, and better on one) |
| `figures/frontier.png` | **Expected cost against CVaR**: the non-dominated frontier, dominated candidates in grey, each λ's choice labelled |
| `figures/scenario_costs_by_lambda.png` | Every scenario's cost under each λ's plan, outage scenarios circled |

## 4. How it's checked

- **Hand example**, worked before solving: demand of 1 case (probability 0.8) or 7 (0.2).
  - 1 worker costs 14 or 80: average 27.2, CVaR₉₅ 80.
  - 2 workers cost 22 or 58: average 29.2, CVaR₉₅ 58.
  - λ = 0 picks 1 worker (27.2). λ = 0.25 picks 2 workers: 29.2 + 0.25 × 58 = 43.7, below 27.2 + 20 = 47.2.
  
  The model matches, and its Rockafellar–Uryasev CVaR equals the directly computed one.
- **CVaR arithmetic by hand:**
  - costs 10/20/30/40 at 1/4 each give CVaR = 40 at 95%, 35 at 50% and 36.25 at 60%;
  - 30 equal scenarios give (worst + half the second worst) / 1.5;
  - the RU function's minimum over a fine grid equals CVaR.
- **For each λ's chosen plan:** CVaR is recomputed by solving the RU linear program on its 30 costs (a second, independent method), and the objective is confirmed to be at or above the proven lower bound.
- **Across λ:** as λ rises, the chosen plan's average cost never falls and its CVaR never rises, which must hold when choosing from a fixed pool. λ = 0 chooses the cheapest-on-average plan (Task 7's SP or better). This is the schedule's Week 11 milestone, "λ = 0 reproduces SP".
- **Every candidate's 30 scenario plans pass Task 7's independent checks:** balances, outages, trucks, workforce, the 95% penalty and the cost rebuild.

## 5. Running it

On the server, after Task 7's full run (the scripts do both in order):

```
python run_stochastic.py --solve      # Task 7
python run_cvar.py --solve            # Task 8: needs Task 7's plans
```

`python run_cvar.py` without `--solve` re-checks everything from the saved plans and redoes the analysis.

## 6. Limitations

1. **Candidates, not a proven optimum:** each λ's plan is the best in the pool, with a proven gap to the lower bound. A better plan might exist inside that gap.
2. **The 95% tail is 1.5 scenarios,** so CVaR₉₅ rests on very few outcomes and carries large sampling error. CVaR₉₀ is reported alongside.
3. **Two-stage, so optimistic** (A12): the recourse sees all 21 days at once, which understates how bad a bad month really is.
4. **Assumed outage probability and lengths** (O1–O5): the tail is dominated by outages, so CVaR is sensitive to those assumptions.
