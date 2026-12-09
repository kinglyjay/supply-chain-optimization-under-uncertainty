# NorthStar: answers to the six research questions

Each answer comes from logged, independently checked results. Numbers are in synthetic cost units (CU). Where a result has a proven range or gap, it's given. `run_research.py` collects the numbers into `results/research/`.

**Status:** all six answered. Task 9's simulation (CPLEX, 2026-11-10) supplies Q4, the simulation part of Q1, and the horizon sweep in Q6.

## Q1. How much does integrated planning save compared with siloed rules?

**From the deterministic plans (Week 5 baseline, Task 6):**
- **Siloed rules cost far more,** mainly by holding stock. On the realistic-cost preset, the siloed baseline costs 621,766 CU against 4b's plan, about **26% more**. On the published base costs the gap is much larger, because those holding costs are high (R2).
- **Integrating workforce and trucks into the plan saves money:**
  - The integrated Layer 5 plan costs 774,047.62 CU.
  - That's **24,557 (3.1%) cheaper** than planning production first and arranging trucks afterwards (798,605).
  - It's **11,151 (1.4%) cheaper** than fitting workers and trucks around the lot-sizing plan (785,198).
  - The fleet of 18 trucks is the binding resource. The integrated plan fills trucks by batching.

**From the simulation on realized demand (Task 9, same demand and outages for every policy):**

| Experiment | Siloed rules | Rolling integrated | Saving | One-shot integrated | Saving |
|---|---:|---:|---:|---:|---:|
| Normal | 1,608,821 | 768,873 | 52.2% | 817,384 | 49.2% |
| High demand | 1,665,372 | 863,117 | 48.2% | 1,367,682 | 17.9% |
| Low demand | 1,612,859 | 672,752 | 58.3% | 1,075,611 | 33.3% |
| Plant outage | 1,554,856 | 769,957 | 50.5% | 1,053,464 | 32.3% |
| High + outage | 1,657,549 | 901,124 | 45.6% | 1,548,683 | 6.6% |

**Answer.** Integrated planning cuts realized cost by about half compared with the siloed rules (46–58% with rolling replanning). It also achieves 100% eventual fill, where the siloed rules reach 96.8–99.9%. Even a one-shot integrated plan that never reacts beats the siloed rules in every experiment, by 7–49%.

- **Where the saving comes from:** mostly holding. The siloed teams keep 9,000–11,000 cases in stock to protect themselves, and holding is expensive in this data (R2). The integrated plans keep about 1,000–1,600.
- **The size depends on that holding cost.** On the realistic-cost preset, the deterministic gap was about 26% (Week 5).
- **What the siloed rules do better:** their on-time fill is higher (97–100%). Integrated plans deliberately use late delivery as a cheap buffer: 100% of customers are served within 3 days, but only 78–93% on the day.

## Q2. What is the value of stochastic planning?

From Task 7 (CPLEX, 30 scenarios):
- **VSS is small: between 0 and 16,508 CU, at most 2.3% of the average-month plan's cost.** The best stochastic plan found (722,962.78, via Task 8's group method) is 573 cheaper than the EV plan's EEV (723,536.20).
- **EVPI is about 9,100–9,700 CU (1.3%), and at most 16,508.** That's the most a perfect forecast could be worth.
- **Why so small:** recourse is cheap and flexible. Late delivery absorbs demand peaks; premium trucks and overtime absorb outages. So the average-month plan already holds up well.
- **Caveats:**
  - **Whole trucks:** re-solved with whole short-notice trucks, the plan costs 7.2% more, so continuous recourse trucks understate cost. On whole trucks, VSS is still about 0.
  - **Two-stage model:** the recourse sees all 21 days at once, so these values are optimistic (A12).

## Q3. What does the cost-versus-CVaR frontier show?

From Task 8 (λ = 0 … 2, CVaR at 95%):
- **Risk is moderate:** bad months (the worst 5%) cost about 10% more than average: 792,707 against 722,963.
- **Outages cause the tail, not demand.** Every tail month is an outage month. Without outages, CVaR would be only 2.6% above average.
- **Protection costs about 2%:**
  - λ = 2 raises average cost by 2.2% (to 739,086);
  - it cuts CVaR by 1.7%, and the worst month by 2.4%;
  - it removes lost sales entirely.
  
  It does this by hedging: more shifts, more booked trucks, and production moved from P2 to P1.
- **No cheap middle ground:** λ = 1 is nearly free but barely protects.
- **Dominated plans:** 10 of 14 candidates are dominated, including the original EEV/SP plan. Gaps are 2.2%–5.0%, mostly from a deliberately conservative bound.

## Q4. Does rolling-horizon replanning improve cost and fill rate?

**Yes, in every experiment simulated.** Rolling against the one-shot plan, on the same realized month:

| Experiment | Cost saving | Eventual fill (rolling vs one-shot) | Lost cases (rolling vs one-shot) |
|---|---:|---|---:|
| Normal | 48,511 (5.9%) | 100% vs 99.45% | 0 vs 374 |
| High demand | 504,565 (36.9%) | 100% vs 91.13% | 0 vs 6,906 |
| Low demand | 402,858 (37.5%) | 100% vs 100% | 0 vs 0 |
| Plant outage | 283,507 (26.9%) | 100% vs 94.39% | 0 vs 3,795 |
| High + outage | 647,559 (41.8%) | 100% vs 85.03% | 0 vs 11,655 |

- **Replanning improves both cost and fill rate, and the gain grows with surprise.** It's small when the month matches the forecast (5.9%), and 27–42% when demand shifts or a plant fails.
- **Why the one-shot plan does so badly:**
  - with high demand or an outage, it runs short and loses sales;
  - with low demand, it keeps producing for the forecast and piles stock at markets.
  
  Rolling sees each change the next morning and adjusts.
- **The cost of rolling:**
  - **plan nervousness:** 14–25% of next-day production is changed between consecutive plans;
  - **lower on-time fill:** 78–93%, against up to 100% for the one-shot plan in the low month, because rolling uses late delivery deliberately.
- **Tractability:** all 105 daily solves were optimal, at a median of 10 seconds.

**What this does and doesn't show:**
- **One realization per experiment.** These are five specific months, not averages with confidence intervals.
- **The one-shot plan is followed rigidly,** by design (R4).
- **The execution doesn't enforce storage limits,** which flatters the one-shot plan in the low-demand month.

So rolling replanning *demonstrably* improved cost and fill in every case simulated. Whether it does so on average would need replications.

## Q5. What do shadow prices reveal about resource bottlenecks?

**LP (Task 3):**
- **Plant capacity is rarely the bottleneck:** line hours carry a price on only 3 of 42 plant-days (days 18–19), and only because of the ending-stock rule.
- **The 95% target never binds** in the deterministic models (fill-rate diagnostic).
- **Dock limits carry small prices** during early stock moves and the build-up for ending stock.
- **Day-1 market prices are genuine kinks** (one-sided slopes), so no single number should be quoted for them.

**Integrated model (computed in `run_research.py`):** Task 6's plan has its whole-number decisions fixed, and Layer 5 is re-solved as an LP. That's the deck's method for truck and labor prices. Binding resources:

| Resource | Binding rows | Largest price | Average price |
|---|---:|---:|---:|
| Open-shift hours | 45 | 1,429.42 CU per hour | 508.09 |
| Crew hours (labor-hours rule) | 33 | 119.12 CU per line hour | 43.47 |
| Truck space | 181 lane-days | 40.41 CU per case | 5.67 |
| Ending stock | 14 | 22.78 CU per case | 14.18 |
| Storage | 2 | 18.93 CU per case | 17.78 |
| Dock | 1 | 9.64 CU per case | 9.64 |
| Line hours (machine) | 1 | 450.00 CU per hour | 450.00 |

**Reading:**
- **The bottleneck is staffed time and truck space, not machine hours.** With the plan's shifts, workers and trucks fixed, an extra hour of open-shift time or crew time is worth a lot, and truck space binds on 181 lane-days. Machine hours bind once.
- **Caution:** these prices hold *given* the fixed plan. They value small changes around it, not adding a whole shift or truck. That's the standard limitation of fixing integers before reading prices. The fleet itself shows no price, because with trips fixed its row has no free variables.

## Q6. How do solve time and optimality gap grow with instance size?

| Model | Size | Solver | Time | Gap |
|---|---|---|---|---|
| Layer 1 LP | 1,260 variables | HiGHS | 0.1 s | optimal |
| Layer 4b (changeovers) | adds about 170 binaries | HiGHS | 1.8 s | optimal |
| Layer 4a (setups) | | HiGHS | 36 s | optimal |
| Layer 5 (workforce + whole trucks), 21 days | about 3,600 variables, several hundred of them whole numbers | HiGHS | about 1 h | 5.6–7.2% |
| Stochastic EV problem (1 scenario's worth) | 3,570 variables | CPLEX | 30 min | 0.9% |
| Stochastic, 5 scenarios | 18,390 variables | CPLEX | 30 min | 3.0% |
| Stochastic, 30 scenarios | 107,640 variables | CPLEX | 30 min | 35%, never left the root |
| Layer 5 + late delivery, 7 days | 1,069 variables | CPLEX | 9 s | optimal (0.10%) |
| Layer 5 + late delivery, 14 days | 2,133 variables | CPLEX | 10 min | 1.55% |
| Layer 5 + late delivery, 21 days | 3,197 variables | CPLEX | 10 min | 2.43% |

**Reading:**
- **Continuous models are trivial.** Adding yes/no decisions raises difficulty sharply.
- **Whole trucks and workforce are what make Layer 5 hard.** Relaxing booked trucks cut the EV gap from 8% to 0.8% with HiGHS.
- **Scenarios multiply size linearly but difficulty much faster:** 1 → 5 → 30 scenarios took the gap from 0.9% to 3% to 35%. That's why the stochastic and CVaR layers needed the group (sample-average) method and proven bounds instead of direct solves.
- **A stronger solver helps a lot** on single-scenario problems (CPLEX reached 0.9% where HiGHS reached 8%), but not enough for the full 30-scenario model.
- **Horizon length matters sharply.** Doubling Layer 5 from 7 to 14 days turns a 9-second optimal solve into a 1.6% gap after 10 minutes. That's why the 7-day rolling window solves to optimality every day, at a median of 10 seconds.
