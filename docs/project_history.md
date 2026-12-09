# Project history

A chronology from the start of the project.

**How to read this:** before `run_all_tests.py` existed, test results were only printed to the screen. So the rows below record **what was reported at the time; they aren't test evidence, and their outputs can't be recovered.** The evidence for the current project is in `results/test_logs/`, which re-runs every test from Task 1 onward. Changes since the baseline commit are in `git log`.

| Stage | What was done | Test results reported at the time | Status now |
|---|---|---|---|
| Deck and plan review | Extracted the deck's equations and reviewed the 15-week plan | No tests | `docs/deck_formulation.md`, `docs/schedule.md` |
| Task 1, first version | Data architecture, generator and validator | 397 checks, then 398 after strengthening a check that let flat error pass; 22 unit tests | Superseded |
| Task 1, your five decisions | SNAP term, plant cost gap, presets, citations, approved values | 405, 393 and 391 checks across three datasets; 29 unit tests | Superseded |
| Forecast trend test | Tested two trend terms against a pass rule fixed in advance | Neither met the rule | Re-run in each log |
| Task 2, first version | LP as Task 2 was written, with a provisional pipeline. Objective 289,562.18 CU | 7 hand examples; 21 of 21 base checks; 44 unit tests | Kept as the `task2_literal` case, and tested for regression |
| Task 2, your decisions | Truck cost per case, market stock, overtime, docks, opening market stock, ending stock. Objective 534,722.17 CU | 11 hand examples; 26 of 26 base checks; 48 unit tests | Current base case |
| Assumptions and Excel | Assumption register and live workbook | 73 assumptions; 7 of 7 Excel tests, including Solver on the hand example | Current, since extended |
| Task 3 | Dual derivation, shadow prices, sensitivity, envelope theorem | Strong duality at 534,722.1692; 25 of 25 prices confirmed; 66 unit tests | Current |
| Task 4 | Revised simplex, HiGHS and MATLAB benchmark | All solvers agree; no variable differs; 83 unit tests | Current |
| Git and test logging | Repository, full test log, and history | First logged run is the first row of `results/test_logs/history.md` | Current |
| Fill-rate diagnostic | Investigated why the fill-rate constraint doesn't bind. No model or data file changed | In the test log from its first logged run | `docs/fill_rate_diagnostic.md` |
| Task 5 | Layer 4 lot-sizing MILP: 4a setups (707,380.07 CU) and 4b changeovers (588,336.17 CU) against the LP (534,722.17 CU) | 3,096 passed, 0 failed (commit f9ee0e9) | Superseded by the R9 change |
| D1-D7 and R9 | You approved D1-D7, and set R9 to 10 case prices. Data regenerated; Layer 4 re-run: 4b 549,704.22 CU with 32 changeovers | In the test log from the next logged run | `docs/milp_formulation.md` |
| Houston dock limit | Your decision: every site's dock limit is at least one full truck. Only Houston changed, 563 to 1,000 cases a day. LP 534,614.33 CU (was 534,722.17); 4b 549,590.30 CU; baseline unchanged | In the test log from the next logged run, with the change logged as a re-baseline | All documents updated |
| 14-day case | Defaults H1-H8 (provisional). Every task rerun on 14 days: Tasks 1-6, baseline, Additional Task 1 and Task 10 locally; Tasks 7-9 on CPLEX (9.0 h, 2026-11-10/11) and re-checked here. Proven VSS ≥ 1,438; rolling cheapest in all 5 experiments; every 21-day conclusion holds | `run_h14.py` in every logged run | `docs/h14_case.md`, `reports/NorthStar_14_vs_21_report.pdf` |
| Task 10 | Dynamic program for one DC (DP = MILP at 200,134.37; stochastic DP 6.2% better than the mean plan; (s, S) on all 21 days), scalability sweep (21 instances; time grows far faster than size; scenarios hardest), final research report (17 sections) | In the test log from its first logged run | `docs/dynamic_programming.md`, `docs/scalability.md`, `reports/NorthStar_final_report.pdf` |
| Task 9 | Rolling-horizon simulator (Layer 8): 7-day window re-solved daily from the real state, one-shot plan, siloed rules, 5 experiments, scalability sweep; all six research questions answered; elastic limits added after a day-3 infeasibility in testing. Run 1 (CPLEX, 2026-11-10): rolling cheapest in all 5 experiments (6-42% below one-shot, 46-58% below siloed), 100% eventual fill, 105/105 daily solves optimal | In the test log from its first logged run | `docs/rolling_horizon.md`, `docs/research_conclusions.md` |
| Task 8 | CVaR risk-averse optimization (Layer 7): Rockafellar-Uryasev CVaR, lambda 0-2, group candidates scored on all 30 scenarios, proven lower bounds; parallel solving. Run 1 (CPLEX, 2026-11-09): caution at lambda 2 costs +2.2% for -1.7% CVaR and no lost sales; outages drive the tail; gaps 2.2-5.0% | In the test log from its first logged run | `docs/cvar_formulation.md` |
| Task 7 | Two-stage stochastic model (Layer 6) on 30 scenarios. HiGHS stalled at the root, so CPLEX was used. Run 1 (2026-11-09): EEV 723,536, WS 713,841, VSS 0-2.3% (about 573 with Task 8's improved plan), EVPI about 9,100-9,700; whole trucks +7.2% | In the test log from its first logged run | `docs/stochastic_formulation.md` |
| Additional Task 1 | Late delivery up to 3 days with penalties and expected churn cost, in the shared model core (off by default). Regression unchanged; with late delivery LP 534,610.76, 4b 549,493.13, Layer 5 758,574.27 CU (−2.0%, 3,519 late cases, on-time fill 94.8%) | In the test log from its first logged run | `docs/late_delivery.md` |
| Task 6 | Layer 5 integrated workforce and transport MILP, with your decisions T1–T5. Integrated plan 774,047.62 CU (gap 7.2%); plan-then-truck 798,604.82; 4b plan with workers and trucks 785,198.17 | Saved plans re-checked in every logged run | `docs/integrated_formulation.md` |
| Week 5 baseline | Siloed-rules simulation: make to order, reorder points, fixed daily trucks. 1,345,916.98 CU per-case on base data, 621,765.87 on the realistic preset | In the test log from its first logged run | `docs/baseline.md`, provisional until Week 9 |

## Versions

- **Before the baseline commit:** not under version control. Earlier file versions can't be recovered.
- **Baseline commit `a604cf1`:** the project through Task 4.
- **After that:** each change and logged test run is a commit.
