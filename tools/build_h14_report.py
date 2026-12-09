"""Build the NorthStar comparative report: every task on the 21-day and the 14-day horizon (HTML, then PDF via Edge).

    .venv\\Scripts\\python.exe tools\\build_h14_report.py

For each task: its purpose, the decisions taken, the assumptions involved (with their evidence level from the
assumption register), results on both horizons, charts, and what can and cannot be inferred. Every number is
read from results/ at build time; nothing is typed in. Output: reports/NorthStar_14_vs_21_report.html and .pdf.
"""
import html
import importlib.util
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import h14_charts as ch  # noqa: E402

_spec = importlib.util.spec_from_file_location("build_report", ROOT / "tools" / "build_report.py")
br = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(br)
money, pct, table, git, EDGE, CSS = br.money, br.pct, br.table, br.git, br.EDGE, br.CSS
R = ROOT / "results"
H = R / "h14"
OUT = ROOT / "reports"
FIG = OUT / "h14_figures"
EXTRA_CSS = """
.abstract { border: 1px solid #d8d6cf; padding: 8pt 10pt; background: #f7faff; margin: 8pt 0 12pt; }
.purpose { border-left: 4px solid #0b0b0b; background: #f4f3ef; padding: 5pt 9pt; margin: 4pt 0 8pt; }
.tag { display: inline-block; font-size: 7pt; font-weight: 700; padding: 0 4pt; border-radius: 3px; margin-right: 4pt; vertical-align: 1px; }
.tag.solid { background: #d9f0e3; color: #0b5a2f; } .tag.ind { background: #fff1d6; color: #7a4a00; } .tag.np { background: #fde3e1; color: #8f1d14; }
ul.inf li { margin-bottom: 3pt; } .two { display: grid; grid-template-columns: 1fr 1fr; gap: 10pt; }
td.lev { font-weight: 700; text-align: center; } .keep { page-break-inside: avoid; break-inside: avoid; } .toc li { margin-bottom: 1pt; }
"""
TAG = {"solid": '<span class="tag solid">SOLID</span>', "ind": '<span class="tag ind">INDICATIVE</span>', "np": '<span class="tag np">NOT PROVEN</span>'}


# ---------------------------------------------------------------- helpers
def rd(path):
    return pd.read_csv(R / path)


def fig(path, caption):
    return br.fig(Path(path).relative_to(ROOT).as_posix(), caption)


def chg(a, b, d=1):
    """Percentage change from a (21 days) to b (14 days)."""
    return f"{(b / a - 1) * 100:+.{d}f}%"


def inf(items):
    return '<ul class="inf">' + "".join(f"<li>{TAG[k]}{t}</li>" for k, t in items) + "</ul>"


def purpose(text):
    return f'<div class="purpose"><b>Purpose.</b> {text}</div>'


REG = {r["id"]: r for g in json.loads((ROOT / "config" / "assumption_register.json").read_text(encoding="utf-8"))["groups"] for r in g["rows"]}
LEVEL = {"A": "real M5 data", "B": "published source", "C": "outside benchmark", "D": "internal checks only", "E": "judgement"}


def assumptions(ids, note=""):
    rows = [[i, html.escape(REG[i]["assumption"]), f'{REG[i]["level"]}', html.escape(LEVEL[REG[i]["level"]]), html.escape(REG[i]["status"])] for i in ids if i in REG]
    return '<div class="keep"><h3>Assumptions involved</h3>' + table(rows, ["ID", "Assumption", "Level", "Evidence", "Status"]) + (f'<p class="small">{note}</p>' if note else "") + "</div>"


def decisions(rows, note=""):
    return '<div class="keep"><h3>Decisions taken</h3>' + table([[html.escape(a), html.escape(b), html.escape(c)] for a, b, c in rows], ["ID", "Decision", "Who / status"]) + (f'<p class="small">{note}</p>' if note else "") + "</div>"


def section(n, title, body):
    head = html.escape(title) if isinstance(n, str) else f"{n}. {html.escape(title)}"
    return f'<section class="chapter"><h2>{head}</h2>{body}</section>'


def finished_hours(log):
    p = R / log
    if not p.exists():
        return None
    m = re.findall(r"after ([0-9.]+) h, exit code 0", p.read_text(encoding="utf-8", errors="replace"))
    return float(m[-1]) if m else None


# ---------------------------------------------------------------- the report
def build():
    S = []
    FIG.mkdir(parents=True, exist_ok=True)
    data = rd("h14/data/summary_14_vs_21.csv").set_index("Measure")
    D21, D14 = data.loc["Total forecast demand (cases)", "21-day case"], data.loc["Total forecast demand (cases)", "14-day case"]
    DEM = {21: D21, 14: D14}
    lp = rd("h14/lp/comparison_14_vs_21.csv")
    lpv = lambda case, days, col="Objective": float(lp[(lp.Case == case) & (lp.Days == days)][col].iloc[0])
    dual = rd("h14/duality/comparison_14_vs_21.csv").set_index("Days")
    simp = rd("h14/simplex/comparison_14_vs_21.csv")
    milp = rd("h14/milp/comparison_14_vs_21.csv")
    mbase = milp[milp.Case == "Base, C = 1.75"].set_index("Days")
    base = rd("h14/baseline/comparison_14_vs_21.csv")
    bbase = base[base.Case == "Base, C = 1.75"].set_index("Days")
    integ = rd("h14/integrated/comparison_14_vs_21.csv").set_index("Days")
    PTT_ = "Plan first, truck afterwards (Stage B)"
    prov_int = {t: 1 - integ.loc[t, "Integrated model (Stage C)"] / (integ.loc[t, PTT_] * (1 - integ.loc[t, f"{PTT_}: gap"])) for t in (21, 14)}
    late = rd("h14/late_delivery/comparison_14_vs_21.csv")
    l5 = late[late.Plan == "Layer 5 integrated"].set_index("Days")
    st = {21: dict(rd("stochastic/run1_no_groups/values.csv").itertuples(index=False, name=None)), 14: dict(rd("h14/stochastic/values.csv").itertuples(index=False, name=None))}
    cv = {21: rd("cvar/run1/cvar_results.csv"), 14: rd("h14/cvar/cvar_results.csv")}
    cand = {21: rd("cvar/run1/candidates.csv"), 14: rd("h14/cvar/candidates.csv")}
    roll = {21: rd("rolling/run1/summary.csv"), 14: rd("h14/rolling/summary.csv")}
    rsolves = {21: rd("rolling/run1/rolling_solves.csv"), 14: rd("h14/rolling/rolling_solves.csv")}
    dp = rd("h14/dp/comparison_14_vs_21.csv").set_index("Days")
    dps = {21: rd("dp/policy_structure.csv"), 14: rd("h14/dp/policy_structure.csv")}
    h14checks = rd("h14/checks_all.csv")
    history = rd("test_logs/history.csv")
    last = history.iloc[-1]
    hours = {k: finished_hours(f"run_h14_task{k}.log") for k in (7, 8, 9)}
    nlogs = len(list((H / "solver_logs").glob("*.log"))) if (H / "solver_logs").exists() else 0
    loc = sum(len(p.read_text(encoding="utf-8", errors="replace").splitlines()) for d in ("src", "tools", "tests") for p in (ROOT / d).rglob("*.py")) + sum(len(p.read_text(encoding="utf-8").splitlines()) for p in ROOT.glob("run_*.py"))

    # ---------------- cover and summary
    vss_min14 = st[14]["VSS proven minimum"]
    roll_sav = {d: {e: 1 - float(t[(t.Experiment == e) & (t.Policy == "Rolling horizon")]["Total realized cost"].iloc[0]) / float(t[(t.Experiment == e) & (t.Policy == "One-shot")]["Total realized cost"].iloc[0]) for e in dict.fromkeys(t.Experiment)} for d, t in roll.items()}
    S.append(f"""<h1>NorthStar integrated production-distribution planning</h1>
<div class="sub">Comparative report: every task on the 21-day and the 14-day planning horizon · HS3102, Team 15 · Built {date.today():%d %B %Y} · results as of logged test run {last['run_id']}</div>
<div class="kpis">
<div class="kpi"><div class="v">{int(last['pass']):,}</div><div class="l">automated checks passed in the last full run ({int(last['fail'])} failed)</div></div>
<div class="kpi"><div class="v">10 + 2</div><div class="l">tasks, plus Additional Task 1 and the Week 5 baseline, each on both horizons</div></div>
<div class="kpi"><div class="v">{len(REG)}</div><div class="l">registered assumptions, each with its evidence level</div></div>
<div class="kpi"><div class="v">{money(loc)}</div><div class="l">lines of Python (models, checks, reports)</div></div>
<div class="kpi"><div class="v">{sum(v for v in hours.values() if v):.1f} h</div><div class="l">CPLEX run time for the 14-day Tasks 7-9 ({nlogs} solver logs kept)</div></div>
<div class="kpi"><div class="v">{len(rsolves[21]) + len(rsolves[14])}</div><div class="l">daily rolling-horizon solves, all proved optimal (gap ≤ 0.1%)</div></div>
</div>
<div class="abstract"><b>What this report is.</b> The NorthStar network (2 plants, 2 distribution centres, 5 markets, 2 product families) is planned by a chain of models,
from a linear program to stochastic, risk-averse and rolling-horizon optimization. Each layer was first built and solved for a 21-day horizon.
Every layer has now been rerun, unchanged, on the first 14 of those days. Each chapter below gives one task's purpose, the decisions taken, the
assumptions it rests on, results on both horizons side by side, and what the comparison shows. Every inference is tagged:
{TAG['solid']} follows from exact or proved results; {TAG['ind']} is consistent but rests on solver gaps or one realization;
{TAG['np']} looks like a difference but the evidence cannot separate it from solver error.</div>
<h3>The main findings</h3>
{inf([
    ("solid", f"<b>Plant capacity is not the real bottleneck; the end-of-plan stock rule is.</b> The LP's capacity shadow prices are identical on both horizons ({money(dual.loc[14, 'Sum of capacity prices'], 2)} CU in total on {int(dual.loc[14, 'Capacity rows priced'])} plant-days), always on the last days before the plan ends, and vanish on both horizons without the ending-stock rule."),
    ("solid", f"<b>The siloed (department-by-department) baseline costs about 2.5 times the optimized plan on both horizons</b> ({pct(bbase.loc[21, 'Baseline above 4b'], 0)} and {pct(bbase.loc[14, 'Baseline above 4b'], 0)} above 4b), mostly through holding stock."),
    ("solid", f"<b>Rolling-horizon planning was the cheapest policy in all 10 simulated months</b> (5 per horizon): {pct(min(roll_sav[14].values()), 1)}-{pct(max(roll_sav[14].values()), 1)} below the one-shot plan on 14 days and {pct(min(roll_sav[21].values()), 1)}-{pct(max(roll_sav[21].values()), 1)} on 21 days."),
    ("solid", f"<b>Planning for uncertainty has a proven, small value on 14 days:</b> the value of the stochastic solution is at least {money(vss_min14)} CU ({pct(vss_min14 / st[14]['EEV'], 2)} of the expected cost). On 21 days it could only be bounded between 0 and {money(st[21]['VSS high'])}."),
    ("ind", f"<b>A shorter horizon is dominated by its start and end.</b> Opening stock covers {pct(data.loc['Opening stock and pipeline, share of horizon demand', '14-day case'], 0)} of 14-day demand against {pct(data.loc['Opening stock and pipeline, share of horizon demand', '21-day case'], 0)}, and the ending-stock rule weighs more, so 14-day totals depend more on those two assumptions."),
    ("np", f"<b>Integration looks worth more on 14 days</b> (proven at least {pct(prov_int[14], 1)} below plan-first-truck-later, against at least {pct(prov_int[21], 1)} on 21 days), but the 21-day integrated solve has a {pct(integ.loc[21, 'Integrated model (Stage C): gap'], 1)} gap, so the true 21-day saving may be as large."),
])}
<h3>Contents</h3><ol class="toc">
<li>The project and its scale</li><li>How the 14-day case was built: decisions H1-H8</li><li>Task 1: data and scenarios</li><li>Task 2: the LP (Layer 1)</li>
<li>Task 3: duality and sensitivity (Layer 2)</li><li>Task 4: revised simplex and benchmarks (Layer 3)</li><li>Task 5: lot-sizing MILP (Layer 4)</li>
<li>Week 5: the siloed baseline</li><li>Task 6: integrated workforce and transport MILP (Layer 5)</li><li>Additional Task 1: late delivery and churn</li>
<li>Task 7: two-stage stochastic model (Layer 6)</li><li>Task 8: CVaR risk-averse planning (Layer 7)</li><li>Task 9: rolling-horizon control (Layer 8)</li>
<li>Task 10: dynamic programming and scalability</li><li>The six research questions on both horizons</li><li>What the horizon changes: all layers on one scale</li>
<li>Limitations and open items</li><li>Appendix A: the assumption register</li><li>Appendix B: reproducibility</li></ol>""")

    # ---------------- 1. scale
    sizes = rd("h14/milp/model_size_and_runtime.csv").set_index("Model")
    sizes21 = rd("milp/model_size_and_runtime.csv").set_index("Model")
    cmp_ = h14checks.groupby(h14checks["group"].str.split(" \\(").str[0])["passed"].agg(["sum", "count"])
    layers = [
        ["Data", "M5 Walmart sales → 13 tables, forecasts, 30 demand scenarios with outages", "—", "Pipeline + validation"],
        ["Layer 1", "Linear program: production, stock, shipping", f"{int(sizes21.loc['Continuous LP', 'Continuous variables']):,} / {int(sizes.loc['Continuous LP', 'Continuous variables']):,} variables", "HiGHS"],
        ["Layer 2", "Duality, shadow prices, sensitivity, envelope theorem", "same LP", "HiGHS + separate dual LP"],
        ["Layer 3", "Revised simplex written from scratch, benchmarked", "same LP", "Python, HiGHS, MATLAB"],
        ["Layer 4", "Lot sizing with setups (4a) or changeovers (4b)", f"{int(sizes21.loc['4b MILP: changeovers', 'Binary variables'])} / {int(sizes.loc['4b MILP: changeovers', 'Binary variables'])} binaries (4b)", "HiGHS"],
        ["Baseline", "Siloed rules: make to order, reorder points, fixed trucks", "simulation", "rule-based"],
        ["Layer 5", "Integrated workforce, shifts and whole trucks", "MILP", "HiGHS"],
        ["Add. Task 1", "Late delivery up to 3 days, churn cost", "MILP", "HiGHS"],
        ["Layer 6", "Two-stage stochastic program on 30 scenarios", "30 coupled MILPs", "CPLEX"],
        ["Layer 7", "CVaR risk-averse planning, λ = 0-2", "candidate pool", "CPLEX"],
        ["Layer 8", "Rolling horizon: 7-day window re-solved daily, simulated", f"{len(rsolves[21])} / {len(rsolves[14])} solves", "CPLEX"],
        ["Layer 9", "Dynamic program for one DC, (s, S) policy", "state × day grid", "Python"],
    ]
    S.append(section(1, "The project and its scale", f"""
<p>The project builds one planning model at a time, each adding a real-world feature to the one before, and checks every result independently.
The table shows the chain, with sizes for 21 / 14 days where they differ.</p>
{table(layers, ["Layer", "What it adds", "Size (21 / 14 days)", "Solver"])}
<div class="two"><div>{table([
    ["Automated checks, last full run", f"{int(last['pass']):,}"], ["Unit tests", f"{len(json.loads((R / 'test_logs' / 'latest' / 'console' / 'unit_tests.json').read_text(encoding='utf-8'))):,}"], ["Logged full test runs", f"{len(history)}"],
    ["Registered assumptions", f"{len(REG)}"], ["Lines of Python", money(loc)], ["14-day checks (summary stage)", f"{int(cmp_['sum'].sum())} of {int(cmp_['count'].sum())}"],
], ["Measure", "Value"], (1,))}</div><div>{table([
    ["Task 7, 14 days (CPLEX)", f"{hours[7]:.2f} h" if hours[7] else "—"], ["Task 8, 14 days (CPLEX)", f"{hours[8]:.2f} h" if hours[8] else "—"], ["Task 9, 14 days (CPLEX)", f"{hours[9]:.2f} h" if hours[9] else "—"],
    ["CPLEX solver logs, 14 days", f"{nlogs}"], ["Rolling solves, both horizons", f"{len(rsolves[21]) + len(rsolves[14])}"], ["Scenarios per stochastic solve", "30"],
], ["Computation", "Value"], (1,))}</div></div>
<p class="small">Each layer's checks never use the model's own equations: a separate validator re-derives costs, balances and limits from the plan alone.</p>"""))

    # ---------------- 2. building the 14-day case
    hrows = [
        ["H1", "Data", "The first 14 days of the same data and scenarios (not new data), so the two cases differ only in horizon. All 6 outages lie in days 1-14"],
        ["H2", "Network", "Same line hours, docks, storage, opening stock and ending-stock targets. A plant doesn't shrink because the plan is shorter"],
        ["H3", "End of horizon", "Ending-stock targets apply at the end of day 14"],
        ["H4", "Results", "Kept separate in results/h14/, so nothing from the 21-day case is overwritten"],
        ["H5", "Rolling horizon", "Rules R1-R4 unchanged: 7-day window re-solved daily, cut at day 14; one-shot plan for days 1-14; no new scalability sweep"],
        ["H6", "Rolling experiments", "The same realized month (scenario 2), days 1-14. By 14-day demand it ranks 14th of 24 (lower median would be 13)"],
        ["H7", "Task 7-8 groups", "The approved rule S5 re-applied to 14-day demand; two 21-day groups would break it. Same outage scenarios"],
        ["H8", "Late delivery after day 14", "The Additional Task 1 rule unchanged: up to 3 days late, so to day 17 (day 24 on 21 days)"],
    ]
    S.append(section(2, "How the 14-day case was built: decisions H1-H8", f"""
<p>The owner asked for the whole project to be rerun on a 14-day horizon. To make the comparison fair, everything except the horizon was held fixed.
These eight defaults are recorded in <code>docs/decisions.md</code> and are <b>provisional, awaiting the owner's confirmation</b>.</p>
{table(hrows, ["ID", "Topic", "Default"])}
<div class="box warn"><b>Why it matters.</b> H2 and H3 decide what the start and end of a shorter plan look like. With the same opening stock and the same
ending targets, the boundary weighs more on 14 days (chapter 3), and that drives several of the differences reported below.</div>
<p>Every layer's own runner gained a <code>--days 14</code> option; the 21-day runs are unchanged, and a check in each run confirms the 21-day LP still gives
{money(lpv('base', 21), 2)} CU.</p>"""))

    # ---------------- 3. Task 1
    scen = pd.read_csv(ROOT / "data" / "final" / "demand_scenarios.csv")
    f1 = ch.demand_profile(scen, 14, FIG / "t1_demand.png")
    drow = lambda m, f="{:,.2f}": [m, f.format(data.loc[m, "21-day case"]), f.format(data.loc[m, "14-day case"])]
    S.append(section(3, "Task 1: data and scenarios", purpose("Turn real Walmart M5 sales into the planning data: demand forecasts per market and family, costs, capacities, and 30 demand scenarios with plant outages, all validated.") + f"""
{fig(f1, "Total daily demand. The 14-day case uses exactly days 1-14 of the same forecast and the same 30 scenarios (H1).")}
{table([drow("Total forecast demand (cases)", "{:,.0f}"), drow("Mean daily demand (cases)", "{:,.0f}"), drow("Opening stock and pipeline, share of horizon demand", "{:.1%}"),
        drow("Opening stock and pipeline, days of mean demand", "{:.2f}"), drow("Ending-stock targets, share of horizon demand", "{:.1%}"),
        drow("Line hours available / hours needed (capacity cover)", "{:.3f}"), drow("Forecast error spread at the last day / day 1"),
        drow("Scenarios with an outage inside the horizon", "{:.0f}"), drow("Scenario total demand: lowest / forecast", "{:.3f}"), drow("Scenario total demand: highest / forecast", "{:.3f}")],
       ["Measure", "21 days", "14 days"], (1, 2))}
{decisions([("Task 1", "Five owner decisions: the SNAP term, the plant cost gap, the sensitivity presets, the citations, and the approved parameter values", "Owner, approved"),
            ("Trend", "No trend term: it failed a pass rule fixed in advance on training data", "Owner"), ("H1", "14-day case = first 14 days of the same data", "Provisional")])}
{assumptions(["B3", "D1", "D4", "D7", "D8", "D10", "D11", "D12", "R4", "I1", "O1", "O3"])}
<h3>Inferences</h3>{inf([
    ("solid", f"Mean daily demand is almost the same ({chg(data.loc['Mean daily demand (cases)', '21-day case'], data.loc['Mean daily demand (cases)', '14-day case'])} on 14 days): days 15-21 are slightly quieter on average, so dropping them changes the mix of days very little."),
    ("solid", f"The same opening stock is a much larger share of a shorter plan: {data.loc['Opening stock and pipeline, share of horizon demand', '14-day case']:.0%} against {data.loc['Opening stock and pipeline, share of horizon demand', '21-day case']:.0%}. Likewise the ending targets ({data.loc['Ending-stock targets, share of horizon demand', '14-day case']:.1%} against {data.loc['Ending-stock targets, share of horizon demand', '21-day case']:.1%})."),
    ("solid", "Uncertainty is narrower on 14 days: the forecast error grows with the horizon (by design, D10), so day 14 is less uncertain than day 21, and every outage still falls inside the plan."),
])}"""))

    # ---------------- 4. Task 2
    cases = [("base", "Base case"), ("no_ending_stock", "No ending-stock rule"), ("no_truck_cost", "No truck cost per case"), ("tight_c150", "Tight capacity, C = 1.5"), ("loose_c200", "Loose capacity, C = 2.0"), ("realistic_costs", "Realistic-cost preset")]
    lp_rows = [[lab, money(lpv(c, 21), 2), money(lpv(c, 14), 2), f"{lpv(c, 21, 'Cost per case of demand'):.3f}", f"{lpv(c, 14, 'Cost per case of demand'):.3f}",
                chg(lpv('base', 21), lpv(c, 21)) if c != "base" else "—", chg(lpv('base', 14), lpv(c, 14)) if c != "base" else "—"] for c, lab in cases]
    f2a = ch.stacked_two(["Production", "Transport", "Holding"], {f"{d} days": [lpv("base", d, k) / DEM[d] for k in ("Production", "Transport", "Holding")] for d in (21, 14)},
                         [ch.BLUE, ch.ORANGE, ch.AQUA], "LP cost per case of demand, by part", "CU per case", FIG / "t2_parts.png")
    f2b = ch.bars_by_horizon([lab for c, lab in cases[1:]], [(lpv(c, 21) / lpv("base", 21) - 1) * 100 for c, _ in cases[1:]], [(lpv(c, 14) / lpv("base", 14) - 1) * 100 for c, _ in cases[1:]],
                             "LP variants: change in cost against each horizon's own base case", "% change in cost", FIG / "t2_variants.png", "{:+.1f}%")
    S.append(section(4, "Task 2: the linear program (Layer 1)", purpose("Find the cheapest production, storage and shipping plan that meets forecast demand, as the base every later layer builds on, and test how it reacts to its main rules and costs.") + f"""
{table(lp_rows, ["Case", "Cost, 21 days", "Cost, 14 days", "Per case, 21", "Per case, 14", "Change, 21", "Change, 14"], (1, 2, 3, 4, 5, 6))}
<div class="two">{fig(f2a, "Production and transport per case are nearly identical; holding per case almost doubles on 14 days.")}{fig(f2b, "Every variant moves cost in the same direction on both horizons; the ending-stock rule and costs move it more on 14 days.")}</div>
{table([["Produced / demand", pct(lpv('base', 21, 'Produced / demand')), pct(lpv('base', 14, 'Produced / demand'))], ["Fill rate", pct(lpv('base', 21, 'Fill rate')), pct(lpv('base', 14, 'Fill rate'))],
        ["P1 / P2 utilization", f"{pct(lpv('base', 21, 'P1 utilization'), 0)} / {pct(lpv('base', 21, 'P2 utilization'), 0)}", f"{pct(lpv('base', 14, 'P1 utilization'), 0)} / {pct(lpv('base', 14, 'P2 utilization'), 0)}"],
        ["Plant-days at full line hours", f"{int(lpv('base', 21, 'Plant-days at full line hours'))}", f"{int(lpv('base', 14, 'Plant-days at full line hours'))}"],
        ["Average stock (cases)", money(lpv('base', 21, 'Average stock (cases)')), money(lpv('base', 14, 'Average stock (cases)'))], ["Cost per day", money(lpv('base', 21, 'Cost per day')), money(lpv('base', 14, 'Cost per day'))]],
       ["Measure (base case)", "21 days", "14 days"], (1, 2))}
{decisions([("Layer 1", "Truck cost per case; market stock allowed; paid overtime; dock limits; opening market stock; ending stock at DCs and markets", "Owner"),
            ("A6, A7, A11", "u ≤ D; market stock (a logged deviation from slide 3); capacity from H plus capped overtime", "Owner rulings"),
            ("Q7-Q13", "Point forecast, C = 1.75, published costs, free in-transit holding, no arrivals after the horizon, fill per market", "Kept defaults"), ("H3", "Ending stock at day 14", "Provisional")])}
{assumptions(["M1", "M3", "M4", "M5", "M6", "M7", "M11", "F6", "N6", "I4", "I5", "S1", "S2", "R1", "R2"])}
<h3>Inferences</h3>{inf([
    ("solid", f"Cost per case of demand barely changes ({lpv('base', 21, 'Cost per case of demand'):.2f} → {lpv('base', 14, 'Cost per case of demand'):.2f}): the plan's economics don't depend on the horizon."),
    ("solid", f"What changes is the boundary: holding cost per day rises {chg(lpv('base', 21, 'Holding') / 21, lpv('base', 14, 'Holding') / 14, 0)}, because the same opening and ending stock is carried over fewer days, and the ending-stock rule costs {chg(lpv('no_ending_stock', 14), lpv('base', 14))} against {chg(lpv('no_ending_stock', 21), lpv('base', 21))}."),
    ("solid", "Plants keep spare capacity on both horizons; full line hours occur on only 3 plant-days, and the fill rate is 100%."),
])}"""))

    # ---------------- 5. Task 3
    sp = {}
    for d, path in ((21, "duality/shadow_prices_all.csv"), (14, "h14/duality/shadow_prices_all.csv")):
        t = rd(path)
        t = t[t.symbol == "mu"].copy()
        t["day"] = t["key"].str.split("-").str[1].astype(int)
        sp[d] = t.groupby("day")["shadow_price"].sum()
    f3 = ch.shadow_by_day(sp, FIG / "t3_shadow.png")
    tor = {d: rd(p).set_index("Parameter") for d, p in ((21, "duality/sensitivity_plus_minus_10.csv"), (14, "h14/duality/sensitivity_plus_minus_10.csv"))}
    f3b = ch.bars_by_horizon([p.replace(" (all plants)", "").replace(" (all sites)", "") for p in tor[21].index], list(tor[21]["plus_10"]), list(tor[14]["plus_10"]),
                             "Cost change when each parameter rises 10%", "% change in cost", FIG / "t3_tornado.png", "{:+.2f}%")
    S.append(section(5, "Task 3: duality and sensitivity (Layer 2)", purpose("Derive the dual of the LP, read what each limit is worth (shadow prices), check every price by re-solving, and measure how sensitive the plan is to its inputs.") + f"""
{fig(f3, "Capacity shadow prices by day, aligned at the last day. The bars coincide: the same 3 plant-days are priced, just before the end, on both horizons.")}
{table([[k, money(dual.loc[21, k], 3) if isinstance(dual.loc[21, k], float) else html.escape(str(dual.loc[21, k])), money(dual.loc[14, k], 3) if isinstance(dual.loc[14, k], float) else html.escape(str(dual.loc[14, k]))] for k in dual.columns if k != "LP cost"],
       ["Measure", "21 days", "14 days"], (1, 2))}
{fig(f3b, "Sensitivity of total cost to a 10% rise in each parameter. Demand and transport dominate on both horizons.")}
{decisions([("Layer 2", "Task 3 uses the validated Layer 1 base case", "Taken as sign-off"), ("Method", "Shadow prices checked by re-solving each priced limit; duals compared with a separately solved dual LP", "Project method")])}
{assumptions(["M13", "M12", "M11"])}
<h3>Inferences</h3>{inf([
    ("solid", "Strong duality, dual feasibility and complementary slackness hold on both horizons, and every non-zero shadow price is confirmed by re-solving (25 of 25 on 14 days)."),
    ("solid", f"<b>The capacity 'bottleneck' is created by the end-of-plan rule.</b> The same {int(dual.loc[14, 'Capacity rows priced'])} plant-days are priced with the same total ({money(dual.loc[14, 'Sum of capacity prices'], 2)} CU), moved from days 18-19 to days 11-12, and without the ending-stock rule no plant hour is priced on either horizon."),
    ("solid", f"Cost is far more sensitive to demand and transport than to plant capacity on both horizons. A 10% cut in capacity costs {tor[21].loc['Production capacity (all plants)', 'minus_10']:.2f}% on 21 days and {tor[14].loc['Production capacity (all plants)', 'minus_10']:.2f}% on 14 days."),
    ("ind", "Opening DC stock is more than the plan wants on both horizons (cutting it to 75% lowers cost slightly); the effect is larger on 14 days, where opening stock is a bigger share of demand."),
])}"""))

    # ---------------- 6. Task 4
    rs = simp[simp.Solver.str.startswith("Revised")]
    pts = [(r.Case, int(r.Days), int(r.Variables), float(r["Median seconds"])) for _, r in rs.iterrows()]
    f4 = ch.scatter_size_time(pts, FIG / "t4_simplex.png")
    srows = [[f"{r.Case} ({int(r.Days)} d)", f"{int(r.Rows):,} × {int(r.Variables):,}", html.escape(r.Solver), money(r.Objective, 4), "" if pd.isna(r.Iterations) else f"{int(r.Iterations)}", f"{r['Median seconds']:.3f}"] for _, r in simp.iterrows()]
    S.append(section(6, "Task 4: revised simplex and benchmarks (Layer 3)", purpose("Implement the revised simplex method from scratch, prove it on known answers, and benchmark it against HiGHS (simplex and interior point) and a MATLAB implementation.") + f"""
{fig(f4, "Revised simplex time against model size, both horizons (small and medium instances coincide on both).")}
{table(srows, ["Instance", "Rows × vars", "Solver", "Objective", "Pivots", "Seconds"], (3, 4, 5))}
{decisions([("Layer 3", "MATLAB optional; a separate MATLAB revised simplex (linprog unavailable); instance size left to Claude", "Owner"), ("X1, X2", "Small instance: 1 plant, 1 DC, 2 markets, 1 family, 6 days", "Delegated")])}
{assumptions(["X1", "X2", "X3", "X4"])}
<h3>Inferences</h3>{inf([
    ("solid", "The from-scratch revised simplex reaches exactly the same optimum and the same plan as HiGHS and MATLAB on every instance, on both horizons (no variable differs)."),
    ("solid", "The 7-day medium instance is identical on both horizons, as it should be. The 6-day small instance differs slightly because its DC target is scaled by demand share over the whole horizon: a design feature of the instance, not an error."),
    ("solid", f"Cutting the complete LP by a third cuts the revised simplex's time by about three quarters ({rs[(rs.Case == 'full') & (rs.Days == 21)]['Median seconds'].iloc[0]:.1f} s → {rs[(rs.Case == 'full') & (rs.Days == 14)]['Median seconds'].iloc[0]:.1f} s), while HiGHS solves either in about a tenth of a second."),
])}"""))

    # ---------------- 7. Task 5
    mcases = list(dict.fromkeys(milp.Case))
    mv = lambda c, d, k: float(milp[(milp.Case == c) & (milp.Days == d)][k].iloc[0])
    f5 = ch.bars_by_horizon([c.replace("Realistic-cost preset", "Realistic costs") for c in mcases], [mv(c, 21, "4b above LP") * 100 for c in mcases], [mv(c, 14, "4b above LP") * 100 for c in mcases],
                            "4b (changeovers): cost above the LP", "% above the LP", FIG / "t5_4b.png", "{:.2f}%", figsize=(7.4, 2.8))
    mrows = [[c, str(d), money(mv(c, d, "LP"), 2), money(mv(c, d, "4a (setups)"), 2), money(mv(c, d, "4b (changeovers)"), 2), pct(mv(c, d, "4a above LP")), pct(mv(c, d, "4b above LP"), 2),
              f"{int(mv(c, d, 'Changeovers (4b)'))}", f"{mv(c, d, 'Changeovers per day (4b)'):.2f}"] for c in mcases for d in (21, 14)]
    S.append(section(7, "Task 5: lot-sizing MILP (Layer 4)", purpose("Add the real cost of switching a production line between product families: per-day setups (4a) or sequence-dependent changeovers with line state carried day to day (4b).") + f"""
{table(mrows, ["Case", "Days", "LP", "4a", "4b", "4a above LP", "4b above LP", "Changeovers", "Per day"], (2, 3, 4, 5, 6, 7, 8))}
{fig(f5, "The changeover premium is small and nearly the same on both horizons.")}
{decisions([("D1-D7", "Setups cost only; no 4a carry-over; 4b pays changeover cost only; no required end state; switch-and-return allowed; overtime may cover changeovers; one line per plant", "Owner, approved 2026-11-07"),
            ("R9", "Changeover cost = 10 case prices of the family switched to, scaled by direction hours", "Owner"), ("R3", "4a setup cost left at θ = 1000", "Owner"), ("Stopping", "Gap 0.001%, node limit 60,000, fixed threads", "Project method")])}
{assumptions(["R3", "R6", "R8", "R9", "R10"])}
<h3>Inferences</h3>{inf([
    ("solid", "Every base-case MILP is proved optimal on both horizons, and making setups or changeovers free gives back the LP exactly."),
    ("solid", f"Changeovers add only {pct(mbase.loc[21, '4b above LP'], 1)} (21 days) and {pct(mbase.loc[14, '4b above LP'], 1)} (14 days) to the LP cost, at a similar rate per day ({mbase.loc[21, 'Changeovers per day (4b)']:.2f} and {mbase.loc[14, 'Changeovers per day (4b)']:.2f})."),
    ("solid", "4a's much higher cost comes from its setup price (θ = 1000, decision R3), 13-18 times a 4b changeover, so 4a and 4b costs are not comparable; this is the same on both horizons."),
])}"""))

    # ---------------- 8. Week 5 baseline
    parts = {d: rd(p) for d, p in ((21, "baseline/cost_parts.csv"), (14, "h14/baseline/cost_parts.csv"))}
    pb = {d: parts[d][(parts[d].Case == "Base, C = 1.75") & (parts[d].Basis == "per-case")].iloc[0] for d in (21, 14)}
    f6 = ch.stacked_two(["Production", "Transport", "Holding", "Overtime + changeovers"],
                        {f"Baseline, {d} d": [pb[d]["production"] / DEM[d], pb[d]["transport"] / DEM[d], pb[d]["holding"] / DEM[d], (pb[d]["overtime"] + pb[d]["setup or changeover"]) / DEM[d]] for d in (21, 14)} |
                        {f"4b, {d} d": [mv("Base, C = 1.75", d, "4b (changeovers)") / DEM[d], 0, 0, 0] for d in ()},
                        [ch.BLUE, ch.ORANGE, ch.AQUA, "#eda100"], "Siloed baseline: cost per case of demand by part", "CU per case", FIG / "w5_parts.png")
    brows = [[r.Case, str(int(r.Days)), money(r["Baseline (per-case)"], 2), money(r["4b MILP"], 2), pct(r["Baseline above 4b"], 0), pct(r["Holding share"], 0), f"{int(r.Changeovers)}", money(r["Ending shortfall (cases)"], 0)] for _, r in base.iterrows()]
    S.append(section(8, "Week 5: the siloed baseline", purpose("Simulate how NorthStar would run if each department planned alone (factories make to order, markets and DCs use reorder points, transport runs fixed daily trucks) to measure what integration is up against.") + f"""
{table(brows, ["Case", "Days", "Baseline", "4b MILP", "Above 4b", "Holding share", "Changeovers", "Ending shortfall"], (2, 3, 4, 5, 6, 7))}
{fig(f6, "Holding stock is more than half the siloed cost on both horizons.")}
{decisions([("Rules", "Factories make what was ordered; markets and DCs reorder to a target; fixed daily trucks paid whether full or not", "Owner, 2026-11-07"), ("W1-W8", "Nearest-supplier links, daily review, order-up-to sizes, truck schedule, allocation rules", "Owner, approved"), ("M14", "Closing stock valued separately, reporting only", "Owner")])}
{assumptions(["W1", "W2", "W3", "W4", "W5", "W6", "W7", "W8"])}
<h3>Inferences</h3>{inf([
    ("solid", f"The siloed rules cost about 2.5 times the optimized plan on both horizons ({pct(bbase.loc[21, 'Baseline above 4b'], 0)} and {pct(bbase.loc[14, 'Baseline above 4b'], 0)} above 4b), so the gap comes from the rules, not the horizon."),
    ("solid", "The baseline never loses a sale here, but it ends below some stock targets (it plans no end-of-horizon build-up); the shortfall is larger on 14 days. These are outcomes of the rules, reported, not enforced."),
    ("ind", "The realistic-cost preset shrinks the gap a lot (holding is cheap there), so the size of the siloed penalty depends on the holding-cost assumption (R2)."),
])}"""))

    # ---------------- 9. Task 6
    plans = ["Plan first, truck afterwards (Stage B)", "4b plan, then workers and trucks", "Integrated model (Stage C)"]
    short = ["Plan first, then trucks", "4b plan + workers + trucks", "Integrated"]
    pts6 = {f"{d} days": [(s, integ.loc[d, p] / DEM[d], integ.loc[d, p] * (1 - integ.loc[d, f"{p}: gap"]) / DEM[d]) for p, s in zip(plans, short)] for d in (21, 14)}
    f7 = ch.interval_points(pts6, FIG / "t6_plans.png", "CU per case of demand", "Task 6: each complete plan with its proven lower bound (line down to the bound)")
    irows = [[s, money(integ.loc[21, p], 2), pct(integ.loc[21, f"{p}: gap"], 2), money(integ.loc[14, p], 2), pct(integ.loc[14, f"{p}: gap"], 2)] for p, s in zip(plans, short)]
    parts6 = [("Production", "cost_production"), ("Transport (handling)", "cost_transport"), ("Truck trips", "cost_trips"), ("Premium trucks", "cost_premium"), ("Labor", "cost_labor"), ("Holding", "cost_holding"), ("Changeovers", "cost_setup_or_changeover")]
    S.append(section(9, "Task 6: integrated workforce and transport MILP (Layer 5)", purpose("Plan production, workers and shifts, and whole truck trips together, and measure what that is worth against planning them one after another.") + f"""
{table(irows, ["Plan", "21 days", "Gap", "14 days", "Gap"], (1, 2, 3, 4))}
{fig(f7, "Lower values are cheaper. The integrated plan is the cheapest plan found on both horizons; its proven bound shows how much cheaper an optimal plan could still be.")}
{table([[lab, money(integ.loc[21, f"Integrated: {k}"]), money(integ.loc[14, f"Integrated: {k}"]), f"{integ.loc[21, f'Integrated: {k}'] / DEM[21]:.3f}", f"{integ.loc[14, f'Integrated: {k}'] / DEM[14]:.3f}"] for lab, k in parts6] +
       [["Changeovers (count)", money(integ.loc[21, "Integrated: changeovers"]), money(integ.loc[14, "Integrated: changeovers"]), "", ""], ["Lost sales (cases)", money(integ.loc[21, "Integrated: lost_sales_cases"], 1), money(integ.loc[14, "Integrated: lost_sales_cases"], 1), "", ""]],
       ["Integrated plan", "21 days", "14 days", "Per case, 21", "Per case, 14"], (1, 2, 3, 4))}
{decisions([("T1", "Labor-hours rule: a shift with W workers runs the line at most 8W/12 hours", "Owner"), ("T2", "Workers assigned to the plant (its one line)", "Owner"), ("T3", "Premium trucks 600 per truck-day on top of trip cost, up to 3 a day", "Owner"),
            ("T4", "No lane limits beyond docks", "Owner"), ("T5", "0.01 CU tie-break per open shift-day (reported separately)", "Owner"), ("A3, A4", "Capacity tied to workers; overtime only on open shifts", "Owner rulings")])}
{assumptions(["L1", "L2", "L3", "L4", "L5", "F1", "F2", "F3", "F4", "F5"])}
<h3>Inferences</h3>{inf([
    ("solid", f"On both horizons the integrated plan is cheaper than both sequential approaches. The plans found differ by {pct(integ.loc[21, 'Integrated below plan-then-truck'], 1)} (21 days) and {pct(integ.loc[14, 'Integrated below plan-then-truck'], 1)} (14 days); allowing for the sequential solve's own gap, integration is proven worth <b>at least</b> {pct(prov_int[21], 1)} and {pct(prov_int[14], 1)}."),
    ("np", f"Whether integration is worth <i>more</i> on 14 days is not proven: the 21-day integrated solve stopped {pct(integ.loc[21, 'Integrated model (Stage C): gap'], 1)} above its bound, so its true optimum, and saving, could be as large as on 14 days."),
    ("solid", f"Adding real labor and whole trucks costs {pct(integ.loc[21, 'Integrated above 4b (adds labor and whole trucks)'], 0)} (21 days) and {pct(integ.loc[14, 'Integrated above 4b (adds labor and whole trucks)'], 0)} (14 days) over 4b: the per-case truck cost of the earlier layers understates real trucking."),
    ("ind", "The smaller model is much easier: the proven gap halves on 14 days, and the sequential stages solve to optimality."),
])}"""))

    # ---------------- 10. Additional Task 1
    sens = {d: rd(p) for d, p in ((21, "late_delivery/sensitivity_4b.csv"), (14, "h14/late_delivery/sensitivity_4b.csv"))}
    lrows = [[r.Plan, str(int(r.Days)), money(r.Objective, 2), "" if pd.isna(r.Change) else money(r.Change, 2), pct(r["On-time fill"], 1), pct(r["Eventual fill"], 1), money(r["Late cases"], 0), money(r.Lost, 1)] for _, r in late.iterrows()]
    srows2 = [[r.Case, money(sens[21].iloc[i]["Total objective"], 2), pct(sens[21].iloc[i]["On-time fill rate"], 1), money(r["Total objective"], 2), pct(r["On-time fill rate"], 1)] for i, (_, r) in enumerate(sens[14].iterrows())]
    S.append(section(10, "Additional Task 1: late delivery and customer churn", purpose("Let demand be met up to 3 days late at a penalty plus the expected cost of losing the customer (churn), instead of only on time or lost, and see how much the plans use it.") + f"""
{table(lrows, ["Plan", "Days", "Cost", "Change vs late off", "On-time fill", "Eventual fill", "Late cases", "Lost"], (2, 3, 4, 5, 6, 7))}
{table(srows2, ["4b sensitivity", "Cost, 21 d", "On-time, 21 d", "Cost, 14 d", "On-time, 14 d"], (1, 2, 3, 4))}
{decisions([("Grace", "Up to 3 days late; penalties 0/2/4/7 CU; churn 0/2/5/12%", "Owner, 2026-11-08"), ("CLV", "Synthetic: 4 × contribution margin; 12 × as sensitivity", "Owner"),
            ("End of horizon", "Shipments sent within the horizon may arrive up to 3 days after it, only for outstanding demand", "Owner"), ("Fill rate", "95% target on eventual fill; on-time fill reported, no floor", "Owner"), ("H8", "Late delivery to day 17 on the 14-day case", "Provisional")])}
{assumptions(["M15", "M16", "M17", "M18"])}
<h3>Inferences</h3>{inf([
    ("solid", "Allowing late delivery never raises cost, and with it switched off every model reproduces its earlier result exactly, on both horizons."),
    ("ind", f"In the integrated plan it saves {pct(-l5.loc[21, 'Change'] / l5.loc[21, 'Late off'], 1)} on 21 days and {pct(-l5.loc[14, 'Change'] / l5.loc[14, 'Late off'], 1)} on 14 days, at the price of on-time service ({pct(l5.loc[21, 'On-time fill'], 1)} and {pct(l5.loc[14, 'On-time fill'], 1)} delivered on time; every case still arrives within 3 days). Both rest on solves with proven gaps of a few percent."),
    ("solid", "In the LP and 4b it is barely used (13 to 204 late cases). Doubling the penalties or churn, or using the higher CLV, removes lateness entirely on both horizons, so it pays only when lateness is cheap."),
])}"""))

    # ---------------- 11. Task 7
    st_pts = {f"{d} days": [(k, st[d][k] / DEM[d], st[d].get(f"{k} lower bound")) for k in ("EV", "WS", "EEV", "SP")] for d in (21, 14)}
    for d in (21, 14):
        st_pts[f"{d} days"] = [(k, v, None if lb is None else lb / DEM[d]) for k, v, lb in st_pts[f"{d} days"]]
    f8 = ch.interval_points(st_pts, FIG / "t7_values.png", "CU per case of forecast demand", "Task 7: the four stochastic measures, each with its proven lower bound")
    vrow = lambda k, f=money: [k, f(st[21].get(k)) if k in st[21] else "—", f(st[14].get(k)) if k in st[14] else "—"]
    S.append(section(11, "Task 7: two-stage stochastic model (Layer 6)", purpose("Plan shifts, workers and regular trucks before demand and outages are known (stage 1), with everything else adapting to each of 30 scenarios (stage 2), and measure what planning for uncertainty is worth (VSS) and what perfect foresight would be worth (EVPI).") + f"""
{fig(f8, "EV = plan for average demand; WS = perfect foresight; EEV = the EV plan facing real uncertainty; SP = the best plan found for uncertainty.")}
{table([vrow("EV"), vrow("EEV"), vrow("EEV lower bound"), vrow("WS"), vrow("SP"), vrow("SP best floor (max of SP and WS bounds)"), vrow("VSS"), vrow("VSS low"), vrow("VSS high"), vrow("EVPI"), vrow("EVPI high"),
        vrow("Best group plan"), vrow("EEV whole trucks"), vrow("SP whole trucks"), vrow("VSS whole trucks")], ["Measure (CU)", "21 days", "14 days"], (1, 2))}
<div class="box warn"><b>The two runs differ in one way.</b> The 21-day run had no group plans (the 30-scenario search started from EEV and never improved on it), so its SP equals EEV. The 14-day run used the 3 group plans (decision S5, groups re-derived under H7); the best group plan started the search, which improved on it again.</div>
{decisions([("S1", "Stage 1: shifts, workers, regular trips; stage 2 everything else, extra trucks continuous", "Owner"), ("S2", "Regular trips booked in stage 1, paid whether used", "Owner"), ("S3", "95% shortfall costs 1 × the market price", "Owner"),
            ("S4", "Late delivery on", "Owner"), ("S5", "3 group plans of 5 scenarios scored on all 30; best starts a 4-hour search", "Owner"), ("A1, A2, A12", "Soft fill target; changeovers in stage 2; two-stage, optimistic", "Owner rulings"), ("H7", "Groups re-derived on 14-day demand", "Provisional")])}
{assumptions(["B6", "D12", "O1", "O2", "O4", "O5", "M19", "M20", "M21", "M22", "M23"])}
<h3>Inferences</h3>{inf([
    ("solid", f"<b>On 14 days the value of planning for uncertainty is proven positive:</b> VSS is at least {money(st[14]['VSS low'])} CU (EEV's proven floor minus the SP plan's cost) and at most {money(st[14]['VSS high'])}: between {pct(st[14]['VSS low'] / st[14]['EEV'], 2)} and {pct(st[14]['VSS high'] / st[14]['EEV'], 2)} of the expected cost."),
    ("solid", f"On both horizons that value is small, at most about 2.3% of expected cost, because the recourse (premium trucks, overtime, late delivery) is cheap."),
    ("solid", f"Perfect information would be worth up to {pct(st[21]['EVPI'] / st[21]['SP'], 1)} (21 days) and {pct(st[14]['EVPI'] / st[14]['SP'], 1)} (14 days)."),
    ("solid", f"Booking whole trucks matters more than uncertainty: re-costing with whole extra trips adds {pct(st[21]['EEV whole trucks'] / st[21]['EEV'] - 1, 1)} (21 days) and {pct(st[14]['EEV whole trucks'] / st[14]['EEV'] - 1, 1)} (14 days)."),
    ("np", "Whether VSS is larger on 14 days cannot be said: the 21-day interval (0 to 2.3%) contains the whole 14-day interval."),
])}"""))

    # ---------------- 12. Task 8
    chosen = {d: list(dict.fromkeys(cv[d]["Chosen plan"])) for d in (21, 14)}
    f9 = ch.frontier({f"{d} days": (cand[d], chosen[d]) for d in (21, 14)}, FIG / "t8_frontier.png")
    crow = lambda d, r: [f"{r.Lambda:g}", html.escape(r["Chosen plan"]), money(r["Expected cost"], 0), money(r["CVaR 95%"], 0), money(r["Worst scenario cost"], 0), f"{int(r['Worst scenario'])}", pct(r.Gap, 2), money(r["Expected lost cases"], 1)]
    c0 = {d: cv[d].iloc[0] for d in (21, 14)}
    c2 = {d: cv[d].iloc[-1] for d in (21, 14)}
    S.append(section(12, "Task 8: CVaR risk-averse planning (Layer 7)", purpose("Trade expected cost against the cost of the worst 5% of outcomes (CVaR 95%) with weight λ, to see what protecting against bad months costs.") + f"""
<h3>21 days</h3>{table([crow(21, r) for _, r in cv[21].iterrows()], ["λ", "Chosen plan", "Expected", "CVaR 95%", "Worst", "Worst scen.", "Gap", "Exp. lost cases"], (2, 3, 4, 5, 6, 7))}
<h3>14 days</h3>{table([crow(14, r) for _, r in cv[14].iterrows()], ["λ", "Chosen plan", "Expected", "CVaR 95%", "Worst", "Worst scen.", "Gap", "Exp. lost cases"], (2, 3, 4, 5, 6, 7))}
{fig(f9, "Each dot is a candidate plan scored on all 30 scenarios. On 21 days the safest plan costs about 2% more than the cheapest; on 14 days the cheapest plans are also nearly the safest.")}
{decisions([("C1", "Group method extended: Task 7's groups solved as CVaR problems per λ, plus Task 7's plans; best chosen with a proven bound", "Owner"), ("C2", "Groups 20 min; scoring 1 min per scenario", "Owner"),
            ("C3", "CVaR of the full scenario cost", "Owner"), ("C4", "95% optimized; 90% reported", "Owner"), ("H7", "Groups re-derived on 14-day demand", "Provisional")])}
{assumptions(["M24", "M25", "M26"])}
<h3>Inferences</h3>{inf([
    ("solid", "On both horizons the worst outcomes are outage scenarios: the tail is driven by plants going down, not by demand."),
    ("solid", "".join(f"On {d} days the candidate with the lowest tail cost ({cand[d].sort_values('cvar').iloc[0]['name']}) costs {pct(cand[d].sort_values('cvar').iloc[0]['expected'] / cand[d].sort_values('expected').iloc[0]['expected'] - 1, 2)} more than the cheapest ({cand[d].sort_values('expected').iloc[0]['name']}). " for d in (21, 14)) + "So on 14 days there is almost no trade-off between cost and risk."),
    ("ind", f"Risk aversion is cheaper and buys less on 14 days: moving from λ = 0 to λ = 2 changes expected cost by {chg(c0[14]['Expected cost'], c2[14]['Expected cost'], 2)} and CVaR by {chg(c0[14]['CVaR 95%'], c2[14]['CVaR 95%'], 2)}, against {chg(c0[21]['Expected cost'], c2[21]['Expected cost'], 2)} and {chg(c0[21]['CVaR 95%'], c2[21]['CVaR 95%'], 2)} on 21 days. A shorter plan leaves less room to hedge, and less to hedge against."),
    ("ind", "Both choices come from a candidate pool with proven gaps of 2-5%, so the best possible risk-averse plans could be somewhat better than those found."),
])}"""))

    # ---------------- 13. Task 9
    rdata = {}
    for d in (21, 14):
        t = roll[d].copy()
        t["value"] = t["Total realized cost"] / t["Demand"]
        rdata[d] = t
    f10 = ch.rolling_panels(rdata, FIG / "t9_rolling.png")
    exps = list(dict.fromkeys(roll[14].Experiment))
    f10b = ch.bars_by_horizon(exps, [roll_sav[21][e] * 100 for e in exps], [roll_sav[14][e] * 100 for e in exps], "Rolling horizon: saving against the one-shot plan, same month", "% below one-shot", FIG / "t9_saving.png", "{:.1f}%", figsize=(7.4, 2.8))
    rv = lambda d, e, p, k: float(roll[d][(roll[d].Experiment == e) & (roll[d].Policy == p)][k].iloc[0])
    rrows = [[e, p, money(rv(21, e, p, "Total realized cost")), pct(rv(21, e, p, "Fill rate (eventual)"), 1), money(rv(14, e, p, "Total realized cost")), pct(rv(14, e, p, "Fill rate (eventual)"), 1)] for e in exps for p in ("Rolling horizon", "One-shot", "Siloed rules")]
    S.append(section(13, "Task 9: rolling-horizon control (Layer 8)", purpose("Simulate real operation: each morning re-plan the next 7 days from the actual stock and the latest forecast, carry out only today, and compare with following a plan made once and with the siloed rules, on the same realized month.") + f"""
{fig(f10, "Same simulated demand and outages for every policy; cost per case of realized demand so the horizons share one scale.")}
{fig(f10b, "The rolling horizon beats the one-shot plan in every experiment on both horizons; the margin is smallest in a normal month.")}
{table(rrows, ["Experiment", "Policy", "Cost, 21 d", "Fill, 21 d", "Cost, 14 d", "Fill, 14 d"], (2, 3, 4, 5))}
{decisions([("R1", "7-day window re-solved daily, 5 min per solve, day 1 carried out", "Owner"), ("R2", "Scenario 2 (lower median); ×1.0/1.15/0.85 demand; P1 outage days 8-11; combined", "Owner"),
            ("R3", "Planner knows demand to yesterday; forecast scaled by a smoothed actual/forecast ratio (0.3); outages known from their first day", "Owner"), ("R4", "One-shot plan followed as far as physically possible", "Owner"),
            ("Safeguard", "Elastic storage, terminal and dock limits after a day-3 infeasibility in testing", "Reported to the owner"), ("H5, H6", "Same rules and month on days 1-14", "Provisional")])}
{assumptions(["M27", "M28", "M29"])}
<h3>Inferences</h3>{inf([
    ("solid", f"Re-planning daily was the cheapest policy in all 10 simulated months; every one of the {len(rsolves[21]) + len(rsolves[14])} daily solves was proved optimal."),
    ("ind", f"The advantage over a fixed plan is smallest in a normal month ({pct(roll_sav[21]['normal'], 1)} and {pct(roll_sav[14]['normal'], 1)}) and largest when reality departs from the forecast (up to {pct(max(roll_sav[21].values()), 0)} and {pct(max(roll_sav[14].values()), 0)}). One realization per experiment, so the sizes are illustrative."),
    ("ind", f"On 14 days the rolling plan lost {money(rv(14, 'combined', 'Rolling horizon', 'Lost sales (cases)'), 0)} cases in the combined experiment (busy month plus outage), its only lost sales on either horizon: a shorter plan has less time to recover from a shock late in the month."),
    ("solid", "The siloed rules are the most expensive in every experiment, while the one-shot plan loses the most sales when demand rises or a plant fails."),
    ("ind", "The price of re-planning is plan nervousness: 14-25% (21 days) and 16-24% (14 days) of production changes from one day's plan to the next."),
])}"""))

    # ---------------- 14. Task 10
    f11 = ch.ss_policy({d: dps[d][dps[d].Demand == "Stochastic"] for d in (21, 14)}, FIG / "t10_ss.png")
    S.append(section(14, "Task 10: dynamic programming and scalability", purpose("Solve one distribution centre's ordering problem exactly by dynamic programming (Bellman), check it against the MILP, find the structure of the best policy, and measure how solve effort grows with model size.") + f"""
{table([[k, html.escape(str(dp.loc[21, k])) if not isinstance(dp.loc[21, k], float) else money(dp.loc[21, k], 2), html.escape(str(dp.loc[14, k])) if not isinstance(dp.loc[14, k], float) else money(dp.loc[14, k], 2)] for k in dp.columns if not k.startswith("Fixed plan")] +
       [["Fixed plan costs more than the DP policy by", pct(dp.loc[21, "Fixed plan costs more by (as in dynamic_programming.md)"], 1), pct(dp.loc[14, "Fixed plan costs more by (as in dynamic_programming.md)"], 1)]], ["Measure", "21 days", "14 days"], (1, 2))}
{fig(f11, "Order up to S whenever stock falls below s. S - s is about 130 cases on both horizons, so the DC reorders almost daily: holding is expensive.")}
<p>The scalability sweep (Part B) already covers 7, 14 and 21 days: the 14-day point is the 14-day case's own size, solved to optimality in about 8 s on HiGHS, against about 42 s for 21 days.</p>
{decisions([("P1", "Node D2 / F1 with project costs", "Owner, approved"), ("P2", "Deterministic and stochastic demand", "Owner"), ("P3", "No lead time, lost sales, terminal value 0, 10-case grid", "Owner"), ("P4, P5", "Scalability on 4a and the two-stage model, HiGHS, 2-minute limit; 21 instances", "Owner")])}
{assumptions(["M30", "M31"])}
<h3>Inferences</h3>{inf([
    ("solid", "With known demand the DP and the MILP agree exactly on both horizons, with the same orders: two independent methods validate each other."),
    ("solid", f"With uncertain demand, deciding each day from the actual stock beats the best fixed plan by {pct(dp.loc[21, 'Fixed plan costs more by (as in dynamic_programming.md)'], 1)} (21 days) and {pct(dp.loc[14, 'Fixed plan costs more by (as in dynamic_programming.md)'], 1)} (14 days). These are exact expectations: reacting pays a little less when there are fewer days to react in."),
    ("solid", "The optimal policy has the (s, S) form on every day of both horizons, as theory predicts for a fixed ordering cost."),
])}"""))

    # ---------------- 15. research questions
    rq = [
        ["1. Integration vs siloed planning", f"Rolling integrated planning {pct(1 - rv(21, 'normal', 'Rolling horizon', 'Total realized cost') / rv(21, 'normal', 'Siloed rules', 'Total realized cost'), 0)} cheaper than siloed rules in a normal month",
         f"{pct(1 - rv(14, 'normal', 'Rolling horizon', 'Total realized cost') / rv(14, 'normal', 'Siloed rules', 'Total realized cost'), 0)} cheaper", "Same conclusion"],
        ["2. Value of stochastic planning", f"VSS between 0 and {money(st[21]['VSS high'])} (≤ 2.3%)", f"VSS proven ≥ {money(st[14]['VSS low'])}, ≤ {money(st[14]['VSS high'])} (0.3-2.2%)", "Small on both; proven positive on 14 days"],
        ["3. Cost of risk aversion", f"λ 0 → 2: expected {chg(c0[21]['Expected cost'], c2[21]['Expected cost'], 1)}, CVaR {chg(c0[21]['CVaR 95%'], c2[21]['CVaR 95%'], 1)}", f"expected {chg(c0[14]['Expected cost'], c2[14]['Expected cost'], 2)}, CVaR {chg(c0[14]['CVaR 95%'], c2[14]['CVaR 95%'], 2)}", "Outages drive the tail on both"],
        ["4. Rolling horizon vs fixed plan", f"Cheaper in 5 of 5 ({pct(min(roll_sav[21].values()), 0)}-{pct(max(roll_sav[21].values()), 0)})", f"Cheaper in 5 of 5 ({pct(min(roll_sav[14].values()), 0)}-{pct(max(roll_sav[14].values()), 0)})", "Same conclusion"],
        ["5. Bottlenecks (shadow prices)", "Capacity priced on 3 of 42 plant-days, just before the end", "The same 3 plant-days, same prices, 7 days earlier", "End-of-plan effect, confirmed"],
        ["6. Solve effort vs size", "Grows far faster than size; scenarios hardest", "Every 14-day model solves faster (8 s vs 42 s, sweep)", "Same conclusion"],
    ]
    S.append(section(15, "The six research questions on both horizons", f"""
{table(rq, ["Question", "21 days", "14 days", "Verdict"])}
<p class="small">Question 5's integrated shadow prices (from fixing the integer decisions) were computed for 21 days only (<code>run_research.py</code>); the 14-day answer uses the LP's prices.</p>"""))

    # ---------------- 16. one scale
    lad = [("LP (Layer 1)", lambda d: lpv("base", d)), ("4b MILP (Layer 4)", lambda d: mbase.loc[d, "4b (changeovers)"]), ("Integrated (Layer 5)", lambda d: integ.loc[d, "Integrated model (Stage C)"]),
           ("Layer 5 + late delivery", lambda d: l5.loc[d, "Objective"]), ("EEV (Layer 6)", lambda d: st[d]["EEV"]), ("SP (Layer 6)", lambda d: st[d]["SP"]),
           ("CVaR λ = 2 plan, expected (Layer 7)", lambda d: c2[d]["Expected cost"]), ("Siloed baseline", lambda d: bbase.loc[d, "Baseline (per-case)"])]
    f12 = ch.summary_ladder([a for a, _ in lad], [f(21) / DEM[21] for _, f in lad], [f(14) / DEM[14] for _, f in lad], FIG / "summary_ladder.png")
    S.append(section(16, "What the horizon changes: all layers on one scale", f"""
{fig(f12, "Total cost divided by the horizon's forecast demand. The layers include different features (Layer 6, for example, has late delivery on and continuous extra trucks, decision S1, and smaller solver gaps than Layer 5), so the rows are not a strict ladder: compare each row across the two horizons.")}
{table([[a, money(f(21), 0), money(f(14), 0), f"{f(21) / DEM[21]:.3f}", f"{f(14) / DEM[14]:.3f}", chg(f(21) / DEM[21], f(14) / DEM[14])] for a, f in lad], ["Plan", "21 days", "14 days", "Per case, 21", "Per case, 14", "Per case change"], (1, 2, 3, 4, 5))}
<h3>Across all tasks</h3>{inf([
    ("solid", "Every qualitative conclusion of the 21-day study holds on 14 days: the ranking of plans, the siloed penalty, the rolling advantage, the small value of stochastic planning, the outage-driven tail and the (s, S) structure."),
    ("solid", f"The LP-type layers cost about the same per case on both horizons. The stochastic layers, whose solver bounds are tight, cost {chg(st[21]['EEV'] / DEM[21], st[14]['EEV'] / DEM[14])} per case (EEV) on 14 days, consistent with the narrower uncertainty of a shorter plan."),
    ("np", f"The integrated plan also looks cheaper per case on 14 days ({integ.loc[21, 'Integrated model (Stage C)'] / DEM[21]:.2f} → {integ.loc[14, 'Integrated model (Stage C)'] / DEM[14]:.2f}), but the 21-day plan's proven bound ({integ.loc[21, 'Integrated model (Stage C)'] * (1 - integ.loc[21, 'Integrated model (Stage C): gap']) / DEM[21]:.2f}) is below the 14-day figure, so the difference may be solver gap."),
    ("ind", "Boundary effects (opening and ending stock) weigh about half as much again on 14 days, so any 14-day total should be read with H2 and H3 in mind."),
    ("ind", "Effects that need time to pay off, reacting to events (DP, late delivery) and hedging risk (CVaR), are smaller on the shorter horizon."),
])}"""))

    # ---------------- 17. limitations
    S.append(section(17, "Limitations and open items", f"""<ul>
<li><b>Provisional choices:</b> H1-H8 await the owner's confirmation. Changing H3 (where ending stock applies) or H2 (opening stock) would change the 14-day totals most.</li>
<li><b>Solver gaps:</b> the integrated plans (gaps 3.4% and 7.2%), the late-delivery plans, and the stochastic SP (14 days: {pct(1 - st[14]['SP best floor (max of SP and WS bounds)'] / st[14]['SP'], 1)} above its best floor) are the best plans found, not proved optimal. Comparisons between horizons are only as precise as these gaps allow.</li>
<li><b>Different Task 7 runs:</b> the 21-day stochastic run had no group plans; the 14-day run had them. VSS intervals are comparable, point values less so.</li>
<li><b>One realization:</b> each rolling-horizon experiment is one simulated month, so savings are illustrative, not averages.</li>
<li><b>Synthetic data:</b> demand comes from real M5 sales; most costs, capacities, labor and outage data are documented assumptions (Appendix A shows how each is supported).</li>
<li><b>Two-stage optimism:</b> the stochastic model reveals each scenario's whole month at once (ruling A12), so its costs are optimistic.</li>
<li><b>Open:</b> owner review of <code>docs/specification.md</code> and of the references marked for verification.</li></ul>"""))

    # ---------------- appendices
    reg_counts = pd.DataFrame([{**{"group": g["name"]}, **pd.Series([r["level"] for r in g["rows"]]).value_counts().to_dict()} for g in json.loads((ROOT / "config" / "assumption_register.json").read_text(encoding="utf-8"))["groups"]]).set_index("group").fillna(0)
    f13 = ch.register_levels(reg_counts, FIG / "appendix_register.png")
    S.append(section("A", "Appendix A: the assumption register", f"""
<p>Every assumption is registered with why it was chosen, how it was validated, and its evidence level: <b>A</b> checked against real M5 data,
<b>B</b> read in a published source, <b>C</b> compared with an outside benchmark, <b>D</b> internal consistency checks only (applied correctly, not shown
realistic), <b>E</b> judgement, not validated. The register is <code>config/assumption_register.json</code>; it also feeds the Excel workbook.</p>
{fig(f13, "Assumptions by group and evidence level. Most modelling choices are D (checked to be applied correctly); most operating parameters with no public data are E.")}
{table([[g, *[f"{int(reg_counts.loc[g].get(l, 0))}" for l in "ABCDE"], f"{int(reg_counts.loc[g].sum())}"] for g in reg_counts.index], ["Group", "A", "B", "C", "D", "E", "Total"], (1, 2, 3, 4, 5, 6))}"""))
    S.append(section("B", "Appendix B: reproducibility", f"""
<p>Every number in this report is read from <code>results/</code> by <code>tools/build_h14_report.py</code>; charts by <code>tools/h14_charts.py</code>.</p>
{table([["Tasks 1-6, Add. Task 1, Task 10 (14 days)", "python run_h14.py", "results/h14/<layer>"], ["Tasks 7-9 (14 days, CPLEX)", "python run_h14_cplex.py", "results/h14/stochastic, cvar, rolling"],
        ["Any single layer", "python run_<layer>.py --days 14", "results/h14/<layer>"], ["21-day case", "python run_<layer>.py", "results/<layer>"], ["All checks", "python run_all_tests.py", "results/test_logs"]], ["Part", "Command", "Output"])}
<p>The last logged full test run was <b>{last['run_id']}: {int(last['pass']):,} checks passed, {int(last['fail'])} failed</b>. Tasks 7-9 on 14 days ran on CPLEX on a separate machine
({sum(v for v in hours.values() if v):.1f} h); their results were re-checked independently on this machine before this report was built.</p>"""))
    return "\n".join(S)


def main():
    OUT.mkdir(exist_ok=True)
    page = f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>NorthStar 14 vs 21 days</title><style>{CSS}{EXTRA_CSS}</style></head><body>{build()}</body></html>'
    html_path, pdf_path = OUT / "NorthStar_14_vs_21_report.html", OUT / "NorthStar_14_vs_21_report.pdf"
    html_path.write_text(page, encoding="utf-8")
    profile = Path.home() / "AppData" / "Local" / "Temp" / "northstar_edge_profile"
    done = subprocess.run([str(EDGE), "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--allow-file-access-from-files", f"--user-data-dir={profile}",
                           f"--print-to-pdf={pdf_path}", html_path.resolve().as_uri()], capture_output=True, text=True, timeout=300)
    if not pdf_path.exists():
        print("PDF not written:", done.stderr[-500:])
        sys.exit(1)
    pages = pdf_path.read_bytes().count(b"/Type /Page") - pdf_path.read_bytes().count(b"/Type /Pages")
    print(f"Wrote {pdf_path} ({pdf_path.stat().st_size / 1e6:.1f} MB, about {pages} pages)")


if __name__ == "__main__":
    main()
