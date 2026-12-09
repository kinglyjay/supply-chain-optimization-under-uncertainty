<p align="center"><img src="assets/banner.png" alt="Production-distribution planning under uncertainty: key results" width="100%"></p>

# Supply Chain Optimization Under Uncertainty

<p align="center">
  <img src="https://img.shields.io/badge/python-3.13%20%7C%203.14-blue" alt="Python 3.13 | 3.14">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT licence">
  <img src="https://img.shields.io/badge/checks-4%2C567%20passing-brightgreen" alt="4,567 checks passing">
  <img src="https://img.shields.io/badge/modelling-Pyomo-orange" alt="Pyomo">
  <img src="https://img.shields.io/badge/solvers-HiGHS%20%7C%20CPLEX-lightgrey" alt="HiGHS | CPLEX">
</p>

**How much does a company save by planning production, inventory, staff and trucks together instead of department by department, and how should it plan when demand is uncertain and factories break down?**

This project answers that for **NorthStar Consumer Goods**, a fictional manufacturer with 2 plants, 2 distribution centres and 5 regional markets, using **real Walmart M5 demand**. It builds one optimization model in layers, from a linear program to lot-sizing MILPs, an integrated workforce-and-truck model, two-stage stochastic programming, CVaR risk management and daily rolling-horizon re-planning. Every result is checked independently, on both a 21-day and a 14-day planning horizon.

*HS3102 Operations Research project, Team 15.*

## Quick start

```bash
git clone https://github.com/kinglyjay/northstar-planning.git
cd northstar-planning
pip install -r requirements.txt
python run_lp.py              # solve the base linear program (seconds)
python -m unittest discover -s tests   # 243 unit tests (about a minute)
```

<p align="center"><img src="assets/rolling_vs_fixed.png" alt="Cost saving from daily re-planning versus a fixed plan, by test month, 21 and 14 days" width="85%"></p>

> Costs are in a **synthetic cost unit (CU)**, not real currency. Demand is real; costs, capacities, labour and fleet data are documented synthetic assumptions (`config/assumption_register.json`).

## Key results

| Question | Answer |
|---|---|
| Integrated planning vs siloed departmental rules | Daily re-planned integrated operation cost **46–58% less** in the five simulated 21-day months (one month per test) |
| Joint vs sequential workforce-and-truck planning | **3.1%** cheaper between the plans found; **proven minimum 1.5%** (21 days) and **7.0%** (14 days) |
| Value of planning for uncertainty (VSS) | Small: **0–16,508 CU** (≤ 2.3% of cost) on 21 days; **proven 1,438–10,679 CU** on 14 days |
| Risk (CVaR 95%) | Every bad month is a plant-outage month; protection (λ = 2) costs **+2.2%** average cost for **−1.7%** CVaR |
| Rolling-horizon re-planning vs a fixed plan | Cheapest in **10 / 10** test combinations; 175 daily solves, all proved optimal |
| Bottlenecks | Staffed shift time and truck space bind; machine capacity almost never does |
| Validation | **4,567 automated checks passed, 0 failed** in the last full run |

The full story, from the problem to the answers, is in [`reports/NorthStar_complete_report.pdf`](reports/NorthStar_complete_report.pdf).

## The model, layer by layer

<p align="center"><img src="assets/network.png" alt="NorthStar network: 2 plants, 2 DCs, 5 markets, 14 lanes" width="70%"></p>


| Layer | Model | Code | Results |
|---|---|---|---|
| Data | M5 demand → 13 tables, forecasts, 30 demand/outage scenarios | `src/northstar/data`, `run_data_pipeline.py` | `data/final`, `results/data_summary` |
| 1 | Linear program (production, inventory, shipments) | `src/northstar/lp`, `run_lp.py` | `results/lp` |
| 2 | Duality, shadow prices, sensitivity | `run_duality.py` | `results/duality` |
| 3 | Revised simplex from scratch, benchmarked against HiGHS and MATLAB | `src/northstar/simplex`, `run_simplex.py`, `matlab/` | `results/simplex` |
| 4 | Lot-sizing MILP (setups, sequence-dependent changeovers) | `src/northstar/milp`, `run_milp.py` | `results/milp` |
| — | Siloed rule-based baseline | `src/northstar/baseline`, `run_baseline.py` | `results/baseline` |
| 5 | Integrated workforce + transportation MILP | `src/northstar/integrated`, `run_integrated.py` | `results/integrated` |
| + | Late delivery (up to 3 days) with churn cost | `run_late_delivery.py` | `results/late_delivery` |
| 6 | Two-stage stochastic program, VSS and EVPI | `src/northstar/stochastic`, `run_stochastic.py` | `results/stochastic` |
| 7 | CVaR risk-averse planning | `run_cvar.py` | `results/cvar` |
| 8 | Rolling-horizon control and simulation | `src/northstar/rolling`, `run_rolling.py` | `results/rolling` |
| 9 | Dynamic program, (s, S) policy | `src/northstar/dp`, `run_dp.py` | `results/dp` |
| — | Scalability study, research questions | `run_scalability.py`, `run_research.py` | `results/scalability`, `results/research` |
| — | 14-day horizon case (every layer) | `run_h14.py`, `run_h14_cplex.py` | `results/h14` |

## Repository structure

```
.
├── README.md
├── CITATION.cff
├── assets/                   README images
├── LICENSE
├── requirements.txt
├── run_*.py                  entry points, one per layer (see the table above)
├── config/                   every parameter and seed; the assumption register
├── data/
│   ├── final/                the 13 processed input tables
│   ├── sensitivity/          alternative datasets (presets)
│   ├── metadata/             calibration terms and checksums
│   └── raw/m5/               place the M5 archive here (not included)
├── src/northstar/            the models: data, lp, simplex, milp, baseline, integrated, stochastic, rolling, dp
├── tests/                    unit tests
├── tools/                    report builders, test helpers
├── experiments/              one-off diagnostics
├── matlab/                   MATLAB revised simplex benchmark
├── excel/                    live Excel version of the LP
├── docs/                     formulations, decisions, assumptions, references
├── results/                  every result table, figure and saved plan; test logs
├── reports/                  the final report and the 14-vs-21-day report (PDF)
└── presentation/             final presentation slides and figures
```

## Reports and presentation

- [`reports/NorthStar_complete_report.pdf`](reports/NorthStar_complete_report.pdf): the final report, the complete project from problem to models to answers to verification, on both horizons (58 pages)
- [`reports/NorthStar_14_vs_21_report.pdf`](reports/NorthStar_14_vs_21_report.pdf): every task compared on the 21-day and 14-day horizons, with decisions, assumptions and evidence-tagged inferences (33 pages)
- [`presentation/NorthStar_final_slides.pdf`](presentation/NorthStar_final_slides.pdf): the final presentation slides

## Setup

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt        # Windows: .venv\Scripts\pip install -r requirements.txt
```

- **Solvers:** HiGHS (installed with `highspy`) runs every layer up to Layer 5 and the dynamic program. The stochastic, CVaR and rolling-horizon layers were solved with **CPLEX** (academic licence), which is not installed by pip.
- **Raw data:** download the M5 Forecasting – Accuracy archive (source and MD5 checksum in [`docs/references.md`](docs/references.md)) to `data/raw/m5/m5-forecasting-accuracy.zip`. Only needed to regenerate `data/final`, which is already included.
- **Optional:** Microsoft Edge, which `tools/build_complete_report.py` uses to print the report to PDF.

## Reproducing the results

```bash
python run_data_pipeline.py all      # data and validation
python run_lp.py                     # Layer 1, and so on for each run_*.py
python run_h14.py                    # the 14-day case (re-checks saved CPLEX results)
python run_all_tests.py              # every check, logged to results/test_logs
```

Long solves (`run_integrated.py --solve`, `run_late_delivery.py --solve`, `run_stochastic.py --solve`, `run_cvar.py --solve`, `run_rolling.py --solve`) save their plans; without `--solve`, each script re-checks the saved results instead. Every plan is verified by a separate validator that never uses the model's own equations.

## Documentation

- [`docs/specification.md`](docs/specification.md): every equation as implemented
- [`docs/decisions.md`](docs/decisions.md): all modelling rulings and decisions
- [`docs/assumptions.md`](docs/assumptions.md): every assumption with its evidence level
- [`docs/research_conclusions.md`](docs/research_conclusions.md): answers to the six research questions
- [`docs/h14_case.md`](docs/h14_case.md): the 14-day horizon case
- One formulation document per layer (`docs/*_formulation.md`, `duality.md`, `revised_simplex.md`, `rolling_horizon.md`, `dynamic_programming.md`, `scalability.md`)

## Limitations

Synthetic costs and capacities; integrated and stochastic plans are best-found with proven optimality gaps, not proven optima; each rolling-horizon stress test is one simulated month; the two-stage model reveals each scenario's month at once, so its costs are optimistic.

## Licence

MIT; see [`LICENSE`](LICENSE). The M5 demand data remain subject to their own terms (see `docs/references.md`).
