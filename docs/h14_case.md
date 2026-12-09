# The 14-day case

The whole project rerun on a 14-day planning horizon and compared with the 21-day baseline (owner's request, 2026-11-10). Defaults H1-H8 are in `decisions.md` and are **provisional**. In short: the first 14 days of the same data and scenarios, the same physical network, ending stock at day 14, and every earlier rule unchanged. Every number below is read from the result files. `python run_h14.py` reruns the local tasks and their comparisons. Each layer's own runner takes `--days 14`, and results go to `results/h14/`.

## Status

| Task | 14-day status | Results |
|---|---|---|
| 1 Data | Done | `results/h14/data` |
| 2 LP (Layer 1) | Done | `results/h14/lp` |
| 3 Duality and sensitivity | Done | `results/h14/duality` |
| 4 Revised simplex | Done, MATLAB included | `results/h14/simplex` |
| 5 Lot-sizing MILP | Done, all proved optimal | `results/h14/milp` |
| Week 5 siloed baseline | Done | `results/h14/baseline` |
| 6 Integrated MILP | Done (HiGHS, saved plans) | `results/h14/integrated` |
| Additional Task 1 | Done (HiGHS, saved plan) | `results/h14/late_delivery` |
| 7 Stochastic, 8 CVaR, 9 Rolling | Done: solved on CPLEX (`run_h14_cplex.py`, 9.0 h), re-checked here (15,284, 81 and 62 checks) | `results/h14/stochastic`, `cvar`, `rolling` |
| 10 DP | Done. The scalability sweep already covers 7/14/21 days | `results/h14/dp` |

## Results, 14 against 21 days

| Measure | 21 days | 14 days |
|---|---|---|
| Forecast demand (cases) | 67,986 | 46,470 |
| Opening stock and pipeline, share of horizon demand | 22% | 33% |
| Ending-stock targets, share of horizon demand | 5.7% | 8.4% |
| LP cost | 534,614.33 | 361,447.15 |
| 4b MILP (changeovers) | 549,590.30 (+2.8% on LP, 32 changeovers) | 370,901.47 (+2.6%, 20 changeovers) |
| 4a MILP (setups) | +32.3% on LP | +28.5% on LP |
| Siloed baseline above 4b (per-case basis) | +145% | +149% |
| Integrated plan (Layer 5) | 774,047.62 (gap 7.2%) | 494,743.13 (gap 3.4%) |
| Integrated below plan-first-truck-later | 3.1% | 7.1% |
| Integrated cost per day | 36,859 | 35,339 |
| Layer 5 with late delivery | 758,574.27 (−2.0%) | 489,750.81 (−1.0%) |
| On-time fill with late delivery | 94.8% | 96.0% |
| DP: deterministic DP = MILP | 200,134.37 (19 orders) | 135,614.13 (12 orders) |
| DP: fixed mean-demand plan costs more than the DP policy by | 6.2% | 4.8% |
| Task 7: EEV / SP | 723,536 / 723,536 (no group plans) | 481,436 / 479,622 |
| Task 7: VSS | 0 to 16,508 (≤ 2.3%) | proven 1,438 to 10,679 (0.30-2.2%) |
| Task 7: EVPI | 9,695 (1.3%) | 6,858 (1.4%) |
| Task 8: λ 0 → 2, expected / CVaR95 | +2.2% / −1.7% | +0.13% / −0.31% |
| Task 9: rolling below one-shot | 5.9-41.8%, all 5 experiments | 2.7-31.3%, all 5 experiments |
| Task 9: rolling lost sales | 0 in every experiment | 199 cases in the combined experiment |

## What the shorter horizon shows

1. **The start and end of the plan weigh more.** Opening stock covers a third of the 14-day demand, against a fifth of the 21-day demand. The fixed ending-stock targets are a larger share too. So the ending-stock rule costs more (+14.8% against +9.2% in the LP), and holding cost per day rises by 57%.
2. **The capacity "bottleneck" is the end-of-plan rule, not the plants.** On 14 days the capacity shadow prices are exactly the same, 799.73 in total on 3 plant-days, just moved 7 days earlier (days 11-12 instead of 18-19). Without the ending-stock rule, no plant hour is priced on either horizon. This confirms the 21-day finding independently.
3. **Integration pays on both horizons.** The plans found differ by 3.1% (21 days) and 7.1% (14 days); allowing for the sequential plan's own solver gap (1.6% on 21 days, 0.1% on 14), the proven minimum saving is 1.5% and 7.0%. Whether it pays *more* on 14 days is not proven: the 21-day integrated solve stopped 7.2% above its bound, so its true saving may be as large. The proven gap halves on 14 days (3.4%), and the sequential plans lose 350-773 cases there against 21 for the integrated plan.
4. **The siloed baseline is just as costly.** It is 149% above 4b, against 145%. Holding is still more than half its cost.
5. **Late delivery and the DP gain a little less.** There are fewer days for late delivery or reacting to pay off: −1.0% against −2.0%, and 4.8% against 6.2%. The (s, S) structure holds on every one of the 14 days.
6. **Planning for uncertainty has a proven value on 14 days** (VSS at least 1,438, 0.30% of expected cost), still small, as on 21 days. With the 3 group plans (H7) the search improved on EEV, which the 21-day run without groups did not.
7. **There is almost no cost-risk trade-off on 14 days:** the plan with the lowest tail cost costs 0.13% more than the cheapest, against 2.2% on 21 days. Outage scenarios drive the tail on both.
8. **Re-planning daily stays the cheapest policy** in all 5 experiments; its only lost sales on either horizon (199 cases) come in the 14-day combined month, which leaves less time to recover from a late shock.
9. **Computation is much lighter.** The complete LP has 691 rows and 826 variables, against 1,027 and 1,260. The from-scratch revised simplex takes 529 pivots and 16.6 s, against 779 and 64.8 s. The MILPs solve in seconds instead of minutes.

## Things to know

- **Task 4, small instance:** its DC ending target is scaled by its markets' share of D2's Food demand over the whole horizon, so it is a slightly different instance on 14 days (64,821.66 against 65,005.62). All four solvers agree on it. The medium instance (first 7 days) is identical on both horizons, as it should be.
- **Task 7-8 candidate groups (H7):** two of the 21-day groups break the approved rule on 14-day demand, so the rule was applied again. The outage scenarios are the same, and the groups are in config `candidate_groups_h14`.
- **Rolling base scenario (H6):** scenario 2 is kept. By 14-day demand it ranks 14th of 24, and the lower median would be scenario 13.
- **Additional Task 1 run:** the 14-day solve saved its plan, and was then stopped for low memory during the write-up. The saved plan was re-checked separately: 389 of 389 checks pass.
- `results/h14/rolling/trial_highs` is a HiGHS pipeline trial, not results.

The full comparative report, with every task's purpose, decisions, assumptions, charts and inferences, is `reports/NorthStar_14_vs_21_report.pdf` (`tools/build_h14_report.py`).
