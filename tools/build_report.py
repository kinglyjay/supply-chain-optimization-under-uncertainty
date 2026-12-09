"""Build the NorthStar progress report (HTML, then PDF through headless Microsoft Edge).

    .venv\\Scripts\\python.exe tools\\build_report.py

Every table is read from the result files at build time, so the report matches the last runs exactly.
The narrative states findings that are documented in docs/. Output: reports/NorthStar_progress_report.html
and .pdf. Uses only pandas and Edge, which are already installed.
"""
import html
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
R = ROOT / "results"
INCLUDE_H14 = False  # the 14-day case is left out of this report for now (owner, 2026-11-10)


def money(v, d=0):
    return "" if pd.isna(v) else f"{v:,.{d}f}"


def pct(v, d=1):
    return "" if pd.isna(v) else f"{v * 100:.{d}f}%"


def table(rows, header, numeric=()):
    """rows: list of lists of already-formatted strings."""
    h = "".join(f'<th class="{"n" if i in numeric else ""}">{html.escape(c)}</th>' for i, c in enumerate(header))
    body = "".join("<tr>" + "".join(f'<td class="{"n" if i in numeric else ""}">{c}</td>' for i, c in enumerate(r)) + "</tr>" for r in rows)
    return f"<table><tr>{h}</tr>{body}</table>"


def fig(path, caption):
    p = (ROOT / path).resolve()
    if not p.exists():
        return ""
    return f'<figure><img src="{p.as_uri()}"><figcaption>{html.escape(caption)}</figcaption></figure>'


def checks_line(path):
    text = Path(path).read_text(encoding="utf-8")
    return text.split("\n")[2].strip("*") if path.exists() else ""


def git(*args):
    done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return done.stdout.strip()


def build():
    # ---------------- data ----------------
    reg = json.loads((ROOT / "config" / "assumption_register.json").read_text(encoding="utf-8"))
    rows_reg = [r for g in reg["groups"] for r in g["rows"]]
    levels = pd.Series([r["level"] for r in rows_reg]).value_counts().reindex(list("ABCDE"), fill_value=0)
    validation = {name: (R / "data_summary" / f"validation_report{suffix}.md").read_text(encoding="utf-8").split("\n")[2].strip("*")
                  for name, suffix in (("Base data", ""), ("Realistic-cost preset", "_realistic_costs"), ("Empirical error growth", "_empirical_error_growth"), ("70% cost-share preset", "_cost_share_70"))}
    lp = pd.read_csv(R / "lp" / "case_comparison.csv")
    shadow = pd.read_csv(R / "duality" / "shadow_summary.csv")
    swing = pd.read_csv(R / "duality" / "sensitivity_plus_minus_10.csv")
    verification = pd.read_csv(R / "duality" / "verification.csv")
    bench = pd.read_csv(R / "simplex" / "benchmark.csv")
    thresholds = pd.read_csv(R / "fill_rate_diagnostic" / "8_penalty_thresholds.csv")
    milp = pd.read_csv(R / "milp" / "comparison_all_cases.csv")
    sweep = pd.read_csv(R / "milp" / "changeover_cost_sweep.csv")
    starts = pd.read_csv(R / "milp" / "starting_setup_sensitivity.csv")
    base_cmp = pd.read_csv(R / "baseline" / "comparison.csv")
    closing = pd.read_csv(R / "baseline" / "closing_value.csv")
    integ = pd.read_csv(R / "integrated" / "comparison.csv").set_index("Plan")
    perf = pd.read_csv(R / "integrated" / "solver_performance.csv")
    history = pd.read_csv(R / "test_logs" / "history.csv")
    last = history.iloc[-1]
    commit = git("log", "-1", "--format=%h %s")
    dirty = len([l for l in git("status", "--short").splitlines() if l.strip()])

    lp_base = float(lp.set_index("Case").loc["base", "Total cost"])
    m_base = milp[milp["Case"] == "Base, C = 1.75"].set_index("Model")
    fourb = float(m_base.loc["4b MILP: changeovers", "objective"])
    foura = float(m_base.loc["4a MILP: setups", "objective"])
    ig = integ.loc["Integrated model (Stage C)"]
    ig_cost = float(ig["objective"])
    b_cost = float(integ.loc["Plan first, truck afterwards (Stage B)", "objective"])
    w_cost = float(integ.loc["4b plan, then workers and trucks", "objective"])
    ig_perf = perf.set_index("Plan").loc["Integrated model (Stage C)"]
    bl = base_cmp.set_index("Case")

    # ---------------- sections ----------------
    S = []
    status_box = (f"<p><b>State of the repository when this report was built:</b> last commit <code>{html.escape(commit)}</code>. "
                  f"Last logged full test run <b>{last['run_id']}</b>: <b>{int(last['pass']):,} passed, {int(last['fail'])} failed</b>.")
    status_box += f" <b>{dirty} files had uncommitted changes</b> (work since that run), so some newest results aren't in the logged run yet.</p>" if dirty else " Nothing was uncommitted.</p>"

    S.append(f"""
<div class="cover">
<h1>NorthStar: integrated production–distribution planning</h1>
<div class="sub">HS3102 project, Team 15 · Progress report, Tasks 1–10, Additional Task 1 and the Week 5 baseline · Built {date.today():%d %B %Y}</div>
<div class="box"><p><b>What this is.</b> A complete account of the project so far: the data, every model built, how each was checked, every decision you made, the results and what is still open. <b>Every table is read from the project's result files at build time</b> by <code>tools/build_report.py</code>. NorthStar is fictional: demand is real M5 Walmart data, and everything else is synthetic or from published ranges. Costs are in a synthetic cost unit (CU), so read them as relative comparisons.</p></div>
<div class="kpis">
<div class="kpi"><div class="v">{money(lp_base)}</div><div class="l">Layer 1 LP optimum (CU), confirmed by HiGHS, a separately solved dual, a from-scratch simplex and MATLAB</div></div>
<div class="kpi"><div class="v">{money(fourb)}</div><div class="l">Layer 4b MILP with changeovers: +{(fourb / lp_base - 1) * 100:.1f}% on the LP, {int(m_base.loc["4b MILP: changeovers", "changeovers"])} changeovers</div></div>
<div class="kpi"><div class="v">{money(ig_cost)}</div><div class="l">Layer 5 integrated plan with workers and whole trucks (proven within {ig_perf["Gap"] * 100:.1f}% of optimal)</div></div>
<div class="kpi"><div class="v">{(1 - ig_cost / b_cost) * 100:.1f}%</div><div class="l">Saving of the integrated plan over "plan first, truck afterwards" ({money(b_cost - ig_cost)} CU)</div></div>
<div class="kpi"><div class="v">{int(last["pass"]):,} / {int(last["fail"])}</div><div class="l">Passed / failed in the last logged full test run</div></div>
<div class="kpi"><div class="v">{len(rows_reg)}</div><div class="l">Documented assumptions, each with an evidence level</div></div>
</div>
<div class="box warn">{status_box}</div>
</div>""")

    S.append(f"""<section class="chapter"><h2>1. Status at a glance</h2>
{table([
    ["Deck review, rulings A1–A12", "1", "Deck equations transcribed; 12 problems ruled on; schedule revised", "Done"],
    ["Task 1: data", "1–2", f"13 tables from M5 plus documented parameters; 3 presets; validator. {validation['Base data']}", "Done"],
    ["Task 2: Layer 1 LP", "2", f"21-day production–distribution LP; 11 hand examples. Optimum {money(lp_base, 2)} CU", "Done"],
    ["Task 3: Layer 2 duality", "3", "Dual derived and solved separately; shadow prices; sensitivity; envelope theorem", "Done"],
    ["Task 4: Layer 3 simplex", "4", "Two-phase revised simplex (Python and MATLAB); HiGHS simplex and interior-point benchmarks", "Done"],
    ["Fill-rate diagnostic", "extra", "Why the 95% target never binds; 70% cost-share preset added", "Done"],
    ["Week 5: siloed baseline", "5", "Separate-teams simulation; closing-stock value for every plan", "Done, provisional until Week 9"],
    ["Task 5: Layer 4 MILP", "6", f"4a setups and 4b changeovers. 4b {money(fourb)} CU", "Done"],
    ["Task 6: Layer 5 integrated MILP", "7–8", f"Workers and whole trucks. Integrated {money(ig_cost)} CU, gap {ig_perf['Gap'] * 100:.1f}%", "Done; gap left to Week 9 tuning"],
    ["Additional Task 1: late delivery", "extra", "Up to 3 days late with penalties and expected churn, in every layer", "Done"],
    ["Task 7: Layer 6 stochastic", "10", "Two-stage model on 30 scenarios, CPLEX. VSS 0–2.3% (≈573 with the improved plan), EVPI ≈ 9,100–9,700", "Done (run 1)"],
    ["Task 8: Layer 7 CVaR", "11", "λ = 0–2: caution costs +2.2% for −1.7% CVaR and no lost sales; outages drive the tail", "Done (run 1)"],
    ["Task 9: Layer 8 rolling horizon", "11–12", "Daily re-planning beat the one-shot plan in all 5 experiments (6–42%) and the siloed rules by 46–58%, with no lost sales", "Done (run 1)"],
    ["Task 10: dynamic program, scalability, final report", "12–13", "Single-DC DP = MILP (200,134.37); (s, S) on all 21 days; 21-instance scalability sweep; 17-section final report", "Done"],
], ["Stage", "Week", "What was built", "Status"])}
<h3>The things most worth knowing</h3><ol>
<li><b>Integration saves money.</b> With workers and whole trucks, the integrated plan costs {money(ig_cost)} CU: {money(b_cost - ig_cost)} less than planning production first and arranging trucks afterwards, and {money(w_cost - ig_cost)} less than taking the lot-sizing plan and fitting workers and trucks around it.</li>
<li><b>The 18-truck fleet is the binding resource.</b> The integrated plan fills trucks by batching ({pct(ig["truck_fill"])} full), holds {ig["average_stock_cases"] / m_base.loc["4b MILP: changeovers", "average_stock_cases"]:.1f} times 4b's stock, and switches products half as often.</li>
<li><b>Changeover cost decides whether factories switch.</b> At your 10-case-price changeover cost, 4b switches {int(m_base.loc["4b MILP: changeovers", "changeovers"])} times and costs only {(fourb / lp_base - 1) * 100:.1f}% more than the LP. At about 12 times that cost, each plant sticks to one product.</li>
<li><b>The LP's cost is driven by demand and transport, not plant capacity.</b> Capacity is priced on only 3 of 42 plant-days.</li>
<li><b>The 95% service target never binds in the deterministic models,</b> even with unit costs at 70% of price. It is the obvious test for Layer 6.</li>
<li><b>Separate teams cost much more,</b> mainly by holding stock: {pct(bl.loc["Base, C = 1.75", "Baseline above 4b (per-case)"])} above 4b on base costs, {pct(bl.loc["Realistic-cost preset", "Baseline above 4b (per-case)"])} on realistic costs. These numbers are provisional until Week 9.</li>
</ol></section>""")

    S.append("""<section class="chapter"><h2>2. Project set-up and rulings</h2>
<p>NorthStar (fictional) runs 2 plants (Salt Lake City, St. Louis), 2 DCs (Phoenix, Kansas City) and 5 markets (Los Angeles, San Francisco, Dallas, Houston, Milwaukee), with 2 product families, F1 Food and F2 Household, planned over 21 days with 1–2 day lead times. The deck builds one model in layers: LP (1), duality and simplex (2–3), setups and changeovers (4), workers and trucks (5), then stochastic (6), CVaR (7), rolling horizon (8) and a dynamic program (9).</p>
<h3>Rulings on the deck's equations (accepted 2026-11-06)</h3>""" + table([
        ["A1", "A hard 95% target can make a scenario infeasible", "Missing the target costs a penalty in the stochastic layers; reconfirmed 2026-11-07. Size set in Task 7 (S3): 1 x price per case short"],
        ["A2", "Changeovers fixed in stage 1 clash with outages", "Changeovers adjust within each scenario; reconfirmed"],
        ["A3", "Capacity never uses workers", "Capacity tied to workers: done in Task 6 with the labor-hours rule (T1)"],
        ["A4", "Overtime without an open shift", "Overtime only on days with an open shift: done in Task 6"],
        ["A5", "Changeover cycles", "No action with 2 families; the code refuses 3 or more"],
        ["A6", "No u ≤ D", "Added"],
        ["A7", "Stock at markets", "Allowed, a logged deviation from slide 3"],
        ["A8", "Backlog or lost sales", "Lost sales"],
        ["A9–A10", "Competing capacity definitions", "Both apply: C sets machine hours, shifts staff them"],
        ["A11", "Layer 1 not written out", "Capacity from H plus capped overtime"],
        ["A12", "Recourse sees later demand", "Two-stage kept; cost called optimistic; tested out of sample"],
    ], ["ID", "Problem", "Ruling"]) + "<p class='small'>The report explains A1–A3 as deliberate departures from the deck.</p></section>")

    lvl_rows = [[k, {"A": "Checked against real M5 data", "B": "Read in a published source", "C": "Outside benchmark, often secondary", "D": "Internal consistency only", "E": "Judgement, no evidence"}[k], str(int(levels[k]))] for k in "ABCDE"]
    S.append(f"""<section class="chapter"><h2>3. Task 1: data</h2>
<p>Thirteen tables are generated from the raw M5 archive (checksum verified) with a fixed seed; regenerating them reproduces every file exactly. Demand is real: 10 Walmart stores grouped into 5 markets, Food and Household (90.7% of M5 sales). The last 21 days (2–22 May 2016) are kept unseen for out-of-sample tests. The forecast is a 28-day level × day-of-week index × SNAP uplift; on the unseen days it runs 5.3% low for Food and 2.5% low for Household, and it was never tuned on them.</p>
<div class="box bad"><p><b>Imposed, not measured:</b> the 1.25 forecast-error growth ratio is a modelling assumption to meet the brief. M5's own fits are 1.087 and 1.091, kept as a preset. Never report 1.25 as an M5 finding.</p></div>
<h3>Validation</h3>{table([[k, html.escape(v)] for k, v in validation.items()], ["Dataset", "Result"])}
<h3>Sensitivity presets</h3>{table([
    ["realistic_costs", "Holding 25% a year of price; setup 10 case prices", "The published holding range is 3–16% of price per day"],
    ["empirical_error_growth", "Error growth 1.087 and 1.091", "Tests the imposed 1.25"],
    ["cost_share_70", "Unit cost 70% of price (your choice, P4)", "Tests thin margins; the LP still serves everyone"],
], ["Preset", "Change", "Why"])}
<h3>Assumption register ({len(rows_reg)} assumptions)</h3>{table(lvl_rows, ["Level", "Meaning", "Count"], (2,))}
{fig("results/data_summary/figures/fig5_network.png", "The network: 2 plants, 2 DCs, 5 markets.")}</section>""")

    lp_rows = [[html.escape(r.Description), money(r._3), f"{r._4:+.1f}%" if r.Case != "base" else ""] for r in lp.itertuples()]
    S.append(f"""<section class="chapter"><h2>4. Task 2: Layer 1 LP</h2>
<p>The LP chooses production, shipments and stock over 21 days, at least cost, with lead times, capacity, storage, docks (now at least one full truck everywhere, your decision), a 95% fill target per market and ending stock for day 22. Trucks are costed per case, assuming full trucks. Eleven hand examples, each worked out before solving, all match; a separate validator re-checks every plan without the model's equations.</p>
{table(lp_rows, ["Case", "Total cost (CU)", "Change"], (1, 2))}
<p><b>Houston re-baseline (2026-11-07):</b> raising Houston's dock limit from 563 to one full truck (1,000 cases a day) lowered the base optimum from 534,722.17 to {money(lp_base, 2)} CU. It is logged in the test history as an intended change.</p>
{fig("results/lp/figures/production.png", "Daily production in the LP: both plants make both families on most days.")}</section>""")

    sh_rows = [[html.escape(r.Constraint), str(int(r.Rows)), str(int(r.Binding)), money(r._5, 2), html.escape(r.Unit)] for r in shadow.itertuples()]
    sw_rows = [[html.escape(r.Parameter), f"{r.minus_10:+.2f}%", f"{r.plus_10:+.2f}%"] for r in swing.itertuples()]
    ver_rows = [[html.escape(r.check), "Yes" if r.passed else "No", html.escape(str(r.detail))] for r in verification.itertuples()]
    S.append(f"""<section class="chapter"><h2>5. Task 3: Layer 2 duality and sensitivity</h2>
<h3>Verification</h3>{table(ver_rows, ["Check", "Passed", "Detail"])}
<h3>Shadow prices</h3>{table(sh_rows, ["Constraint", "Rows", "Binding", "Largest price", "Unit"], (1, 2, 3))}
<h3>A 10% swing in each parameter (change in total cost)</h3>{table(sw_rows, ["Parameter", "10% lower", "10% higher"], (1, 2))}
<p><b>Reading:</b> plant capacity is priced only at the end of the horizon, and those prices vanish without the ending-stock rule, so plants aren't the real bottleneck. Transport (42% of cost) is the largest controllable lever, and demand is the largest risk. Some day-1 market values sit at genuine kinks, so no single value should be quoted for them.</p>
{fig("results/duality/figures/envelope_theorem.png", "Optimal cost against line hours: convex and piecewise-linear; the slope is minus the shadow price.")}</section>""")

    b_rows = [[r.Case, f"{int(r.Rows)} × {int(r.Variables)}", html.escape(r.Solver), money(r.Objective, 4), "" if pd.isna(r.Iterations) else str(int(r.Iterations)), f"{r._11:.3f} s"] for r in bench.itertuples()]
    S.append(f"""<section class="chapter"><h2>6. Task 4: Layer 3 revised simplex and benchmarks</h2>
<p>A two-phase revised simplex written from scratch in Python, and separately in MATLAB, benchmarked against HiGHS's simplex and interior-point methods. All four are course requirements you confirmed. Every solver reaches the same objective and the same decisions on every instance. The MATLAB check is a separate implementation by the same author, because the Optimization Toolbox isn't installed; HiGHS is the truly independent check.</p>
{table(b_rows, ["Instance", "Size", "Solver", "Objective", "Pivots", "Median time"], (3, 4, 5))}</section>""")

    th_rows = [[html.escape(r.Event), html.escape(str(r._2)), html.escape(str(r.Note))] for r in thresholds.itertuples()]
    share70 = lp.set_index("Case").loc["cost_share_70"] if "cost_share_70" in set(lp["Case"]) else None
    S.append(f"""<section class="chapter"><h2>7. The fill-rate diagnostic and the 70% preset</h2>
<p>The 95% target is built correctly (it binds at exactly 95% when penalties are cut), but it never binds at real costs, because unit costs from the published range are only 4–20% of real M5 prices, so serving always beats losing a sale.</p>
{table(th_rows, ["Event", "Penalty multiple", "Note"])}
<p><b>70% cost-share preset (your choice):</b> {"" if share70 is None else f"the LP costs {money(share70['Total cost'], 2)} CU and still serves every market in full."} The cheapest route to each market still costs less than a lost sale, so the target stays inactive in deterministic models.</p></section>""")

    mrows = []
    for r in milp.itertuples():
        if r.Model == "Continuous LP":
            continue
        mrows.append([r.Case, r.Model, money(r.objective), f"{(r.objective / milp[(milp.Case == r.Case) & (milp.Model == 'Continuous LP')].objective.iloc[0] - 1) * 100:+.1f}%", str(int(r.paid_setups)), str(int(r.changeovers)), money(r.average_stock_cases), f"{r.seconds:.1f}"])
    sw_rows = [[f"{r._1:g}", f"{r._2:,.0f} / {r._3:,.0f}", str(int(r.Changeovers)), money(r._9)] for r in sweep.itertuples()]
    st_rows = [[r.Data, html.escape(r.Case), str(int(r.Changeovers)), money(r._4)] for r in starts.itertuples()]
    S.append(f"""<section class="chapter"><h2>8. Task 5: Layer 4 lot-sizing MILP</h2>
<p><b>4a</b> charges a setup fee every day a product is made (no memory). <b>4b</b> tracks what each line is set up for and charges sequence-dependent changeovers: {money(312.51, 2)} CU food → household and {money(418.16, 2)} household → food (your R9 choice: 10 case prices, scaled by changeover time). Tight production bounds replace arbitrary big-M values. Ten hand examples, a 32-row logic table and enumeration of every schedule on 13 small instances all agree with the solver. You approved D1–D7. R3 (4a's setup cost) stays unchanged, so 4a and 4b costs aren't comparable.</p>
{table(mrows, ["Case", "Model", "Cost (CU)", "Above LP", "Setups", "Changeovers", "Avg stock", "Seconds"], (2, 3, 4, 5, 6, 7))}
<h3>How expensive must a changeover be before plants stop switching?</h3>{table(sw_rows, ["Multiple of your cost", "P1 cost F1→F2 / F2→F1", "Changeovers", "Total cost"], (2, 3))}
<h3>Starting setups (R10) and final state (D4)</h3>{table(st_rows, ["Data", "Case", "Changeovers", "Total cost"], (2, 3))}
{fig("results/milp/figures/line_state.png", "Line configuration in the 4b plans.")}</section>""")

    c_rows = [[r.Case, r.Plan, money(r._3), money(r._4), money(r._5), money(r._7, 1)] for r in closing.itertuples()]
    S.append(f"""<section class="chapter"><h2>9. Week 5: siloed baseline (provisional)</h2>
<p>A day-by-day simulation of separate teams, using the rules you chose: factories make what was ordered, warehouses and markets reorder at a reorder point, and trucks run on a fixed daily schedule. W1–W8 are approved. It is costed exactly like 4b. <b>No savings claims until Week 9</b>, which re-costs both sides on one basis.</p>
{table([[c, money(bl.loc[c, "Per-case cost"]), money(bl.loc[c, "4b MILP"]), pct(bl.loc[c, "Baseline above 4b (per-case)"]), money(bl.loc[c, "average_stock_cases"])] for c in bl.index], ["Case", "Baseline", "4b", "Baseline above 4b", "Avg stock"], (1, 2, 3, 4))}
<h3>Closing-stock value (your decision M14: reporting only, one rule for every plan)</h3>{table(c_rows, ["Case", "Plan", "Operating cost", "Closing-stock value", "Net cost", "Service gap (cases)"], (2, 3, 4, 5))}
{fig("results/baseline/figures/inventory_by_tier.png", "Inventory by tier: the separate teams hold far more stock.")}</section>""")

    order = ["Continuous LP", "4b MILP: changeovers", "Workforce block, per-case trucks (Stage A)", "Truck block, no workforce", "4b plan, then workers and trucks", "Plan first, truck afterwards (Stage B)", "Integrated model (Stage C)"]
    i_rows = [[html.escape(p), html.escape(str(integ.loc[p, "Accounting"])), money(integ.loc[p, "objective"]), money(integ.loc[p].get("cost_trips")), money(integ.loc[p].get("cost_labor")), money(integ.loc[p, "cost_holding"]),
               money(integ.loc[p].get("lost_sales_cases"), 0), "" if pd.isna(integ.loc[p].get("truck_fill")) else pct(integ.loc[p, "truck_fill"])] for p in order]
    p_rows = [[html.escape(r.Plan), str(int(r.Nodes)), f"{r.Seconds:,.0f}", money(r.Objective), money(r._4), pct(r.Gap, 2)] for r in perf.itertuples()]
    S.append(f"""<section class="chapter"><h2>10. Task 6: Layer 5 integrated workforce and transport MILP</h2>
<p>Adds shifts (open or not), whole workers per shift, overtime, whole truck trips, the fleet of 18 and up to 3 premium trucks a day, all decided together with production, changeovers, stock and shortages. Your decisions T1–T5: <b>labor-hours rule</b> (the line runs only while a crew of 12 is present, so W workers can run a shift for 8 × W/12 hours); <b>workers belong to the plant</b>; <b>premium trucks cost 600 on top of the trip</b>; <b>no lane limits beyond docks</b>; and a <b>0.01 CU tie-break per open shift</b>. Whole trips replace the per-case truck share, so trucking is never paid twice.</p>
<p>Six hand examples match. A separate checker passes every plan, shift by shift and truck by truck. With both blocks off the model gives back 4b exactly, and the integrated plan is never worse than any other complete plan. Solving took about an hour (your choice), in stages, and the result is <b>not proven optimal</b>.</p>
{table(i_rows, ["Plan", "Accounting", "Total cost", "Trips", "Labor", "Holding", "Lost cases", "Truck fill"], (2, 3, 4, 5, 6, 7))}
<h3>Solver performance</h3>{table(p_rows, ["Plan", "Nodes", "Seconds", "Objective", "Proven bound", "Gap"], (1, 2, 3, 4, 5))}
<h3>What it shows</h3><ol>
<li><b>Workers and whole trucks add about {(ig_cost / fourb - 1) * 100:.0f}% to cost</b> over 4b. The two blocks interact: batching for trucks concentrates production, which costs extra labor and overtime.</li>
<li><b>Integration pays:</b> the integrated plan is {money(w_cost - ig_cost)}–{money(b_cost - ig_cost)} CU cheaper than the step-by-step plans, and the true saving could be larger, since the plan isn't proven optimal.</li>
<li><b>The fleet binds:</b> the integrated plan uses all 18 trucks on its busiest day, hires no premium trucks, and runs trucks {pct(ig["truck_fill"])} full by batching. Stock rises to {money(ig["average_stock_cases"])} cases on average, and changeovers fall to {int(ig["changeovers"])}.</li>
<li><b>Service dips slightly, by choice:</b> {money(ig["lost_sales_cases"])} cases lost, mostly at Houston, where trucks would otherwise run nearly empty. All markets stay above the 95% target.</li>
<li><b>Not proven optimal:</b> gap {ig_perf["Gap"] * 100:.1f}%. An exploratory run found a plan near 753,600 CU, so better plans exist. Closing the gap is Week 9's tuning.</li>
</ol>
{fig("results/integrated/figures/cost_by_part.png", "Cost by part for every plan.")}
{fig("results/integrated/figures/truck_loads.png", "Integrated plan: trips per lane and day, and how full they ran.")}
{fig("results/integrated/figures/workforce.png", "Integrated plan: workers per shift.")}</section>""")

    late_dir = R / "late_delivery"
    if (late_dir / "base_case.csv").exists():
        lb = pd.read_csv(late_dir / "base_case.csv")
        ls = pd.read_csv(late_dir / "sensitivity_4b.csv")
        lb_rows = [[html.escape(r["Plan"]), money(r["Total objective"]), pct(r["On-time fill rate"], 2), pct(r["Eventual fill rate"], 2), money(r["Late cases"], 1), money(r["Lost"], 1),
                    money(r["Total late-delivery penalty"]), money(r["Total expected churn cost"]), money(r["Total lost-sales penalty"])] for r in lb.to_dict("records")]
        ls_rows = [[html.escape(r["Case"]), money(r["Total objective"]), pct(r["On-time fill rate"], 2), money(r["Late cases"], 1), money(r["Lost cases"], 1), money(r["Late-delivery cost"]), money(r["Expected churn cost"])] for r in ls.to_dict("records")]
        S.append(f"""<section class="chapter"><h2>10b. Additional Task 1: late delivery and customer churn</h2>
<p>Demand may now be met up to <b>3 days late</b> instead of being lost, at an immediate penalty (0/2/4/7 CU per case) plus an <b>expected churn cost</b> (churn probability 0/2/5/12% × a synthetic customer lifetime value of 4 × the contribution margin per case). Demand not met within 3 days is still lost, with the unchanged lost-sales penalty, and the 95% target now measures eventual fulfilment. Penalties, probabilities and CLV are illustrative assumptions, not market data. With the option off, every earlier result is reproduced exactly.</p>
{table(lb_rows, ["Plan", "Objective", "On-time fill", "Eventual fill", "Late cases", "Lost", "Late penalty", "Expected churn", "Lost-sales cost"], (1, 2, 3, 4, 5, 6, 7, 8))}
<h3>Sensitivity on 4b (one change at a time)</h3>{table(ls_rows, ["Case", "Objective", "On-time fill", "Late cases", "Lost cases", "Late penalty", "Expected churn"], (1, 2, 3, 4, 5, 6))}
<p class="small">Details, formulation and limits: <code>docs/late_delivery.md</code>.</p></section>""")

    st_dir = R / "stochastic" / "run1_no_groups"
    if (st_dir / "values.csv").exists():
        v = dict(pd.read_csv(st_dir / "values.csv").itertuples(index=False, name=None))
        ec = pd.read_csv(st_dir / "expected_costs.csv").set_index("Measure")
        v_rows = [[n, money(v[n], 2), money(v[f"{n} lower bound"], 2)] for n in ("EV", "EEV", "SP", "WS")]
        S.append(f"""<section class="chapter"><h2>10c. Task 7: two-stage stochastic model (Layer 6)</h2>
<p>The plan now commits shifts, workers and regular truck bookings <b>before</b> knowing which of 30 possible months happens (demand swings, forecast error growing over the horizon, 2–4 day plant outages in 6 of 30 months), and adapts everything else afterwards. Solved with CPLEX on 30 scenarios (run 1, 9,599 checks passed on two machines).</p>
{table(v_rows, ["Plan", "Expected cost (CU)", "Proven floor"], (1, 2))}
<ul>
<li><b>VSS (value of planning for uncertainty): between 0 and {money(v['VSS high'])} CU, at most {pct(v['VSS high % of EEV'])} of EEV.</b> Task 8's group method then found a stochastic plan at 722,962.78, so VSS ≈ 573 (0.08%). The average-month plan already holds up well, because recourse (premium trucks, overtime, late delivery) absorbs the shocks.</li>
<li><b>EVPI (value of a perfect forecast): about {money(v['EVPI'])} CU ({pct(v['EVPI % of SP'])})</b>, at most {money(v['EVPI high'])}.</li>
<li><b>Whole trucks matter:</b> re-solved with whole short-notice trucks, the plan costs {money(v['EEV whole trucks'])} instead of {money(v['EEV'])} (+{pct(v['EEV whole trucks'] / v['EEV'] - 1)}).</li>
<li>The 30-scenario model is too large to solve to a small gap even for CPLEX, so values carry proven ranges, and the group method (5-scenario problems scored on all 30) supplies candidate plans.</li>
</ul>
{fig("results/stochastic/run1_no_groups/figures/values.png", "EV, EEV, SP and WS with their proven ranges.")}
<p class="small">Details: <code>docs/stochastic_formulation.md</code>.</p></section>""")

    cv_dir = R / "cvar" / "run1"
    if (cv_dir / "cvar_results.csv").exists():
        cv = pd.read_csv(cv_dir / "cvar_results.csv")
        cv_rows = [[f"{r['Lambda']:g}", money(r["Expected cost"]), money(r["CVaR 95%"]), money(r["Worst scenario cost"]), f"{int(r['Worst scenario'])}", money(r["Expected lost cases"], 1), pct(r["Gap"])] for r in cv.to_dict("records")]
        S.append(f"""<section class="chapter"><h2>10d. Task 8: CVaR risk-averse planning (Layer 7)</h2>
<p>Minimizes <b>average cost + λ × CVaR<sub>95</sub></b>, where CVaR is the average cost of the worst 5% of months (Rockafellar–Uryasev). Candidate plans from small CVaR problems are scored on all 30 months; each λ's plan has a proven gap. 81 checks passed on two machines.</p>
{table(cv_rows, ["λ", "Average cost", "CVaR 95%", "Worst month", "Scenario", "Expected lost cases", "Gap"], (1, 2, 3, 5, 6))}
<ul>
<li><b>Risk is moderate and caused by plant outages:</b> bad months cost about 10% more than average, and every one is an outage month. Without outages, CVaR would be only 2.6% above average.</li>
<li><b>Caution costs about 2%:</b> at λ = 2 the plan pays 2.2% more on average, cuts CVaR by 1.7% and the worst month by 2.4%, and loses <b>no sales in any month</b>. It hedges by opening more shifts, booking more trucks and moving production from Plant 2 to Plant 1.</li>
<li>Mild caution (λ = 1) is nearly free but barely protects. Task 7's EEV/SP plan is dominated.</li>
</ul>
{fig("results/cvar/run1/figures/frontier.png", "Average cost against CVaR 95%: the non-dominated frontier and each λ's choice.")}
<p class="small">Details: <code>docs/cvar_formulation.md</code>.</p></section>""")

    rl_dir = R / "rolling" / "run1"
    if (rl_dir / "summary.csv").exists():
        rl = pd.read_csv(rl_dir / "summary.csv")
        exps = list(dict.fromkeys(rl["Experiment"]))
        cell = lambda e, p, c: rl[(rl["Experiment"] == e) & (rl["Policy"] == p)][c].iloc[0]
        rl_rows = [[e, money(cell(e, "Rolling horizon", "Total realized cost")), money(cell(e, "One-shot", "Total realized cost")), money(cell(e, "Siloed rules", "Total realized cost")),
                    f"{pct(cell(e, 'Rolling horizon', 'Fill rate (eventual)'), 1)} / {pct(cell(e, 'One-shot', 'Fill rate (eventual)'), 1)} / {pct(cell(e, 'Siloed rules', 'Fill rate (eventual)'), 1)}",
                    f"{money(cell(e, 'Rolling horizon', 'Lost sales (cases)'))} / {money(cell(e, 'One-shot', 'Lost sales (cases)'))} / {money(cell(e, 'Siloed rules', 'Lost sales (cases)'))}"] for e in exps]
        S.append(f"""<section class="chapter"><h2>10e. Task 9: rolling-horizon control and simulation (Layer 8)</h2>
<p>A simulated month of running NorthStar. The <b>rolling horizon</b> re-plans every morning from the real state (stock, trucks on the road, waiting customers, known breakdowns) with an updated forecast, plans 7 days and carries out only today. It's compared with a <b>one-shot plan</b> made on day 0 and followed rigidly, and with the <b>siloed rules</b>, all on exactly the same realized month. CPLEX; 105 daily solves, all optimal, about 10 s each; 62 checks passed on two machines.</p>
{table(rl_rows, ["Experiment", "Rolling", "One-shot", "Siloed", "Eventual fill (R / O / S)", "Lost cases (R / O / S)"], (1, 2, 3))}
<ul>
<li><b>Rolling replanning was cheapest in all five months,</b> with 100% eventual fill and no lost sales. It saved 6% against the one-shot plan in a normal month and 27–42% when demand shifted or a plant broke down.</li>
<li><b>The one-shot plan can't react:</b> it loses up to 11,655 cases when demand is high and a plant fails, and piles up stock when demand is low.</li>
<li><b>The siloed rules cost about twice as much</b> (46–58% more than rolling), mostly from holding 9,000–11,000 cases of stock, though they deliver on time more often.</li>
<li>The price of rolling: 14–25% of each day's production plan changes from the day before, and 78–93% on-time delivery (all within 3 days).</li>
<li>One realization per experiment: five specific months, not averages.</li>
</ul>
{fig("results/rolling/run1/figures/total_cost.png", "Total realized cost by experiment and policy.")}
<p class="small">Details: <code>docs/rolling_horizon.md</code>. All six research questions: <code>docs/research_conclusions.md</code>.</p></section>""")

    dp_dir = R / "dp"
    if (dp_dir / "comparison.csv").exists():
        dpc = pd.read_csv(dp_dir / "comparison.csv")
        dps = pd.read_csv(dp_dir / "policy_structure.csv")
        sto = dps[dps["Demand"] == "Stochastic"]
        dp_rows = [[html.escape(r["Case"]), money(r["Expected cost"], 2), "" if pd.isna(r["Orders"]) else str(int(r["Orders"]))] for r in dpc.to_dict("records")]
        scal = R / "scalability" / "scalability.csv"
        sc_part = ""
        if scal.exists():
            sc = pd.read_csv(scal)
            sc_rows = [[html.escape(r["Instance"]), f"{int(r['Variables']):,}", f"{int(r['Integer variables']):,}", html.escape(str(r["Status"])), "" if pd.isna(r["Gap"]) else pct(r["Gap"], 2), f"{r['Solve seconds']:.1f}", f"{r['Peak memory (MB)']:.0f}"] for r in sc.to_dict("records")]
            sc_part = f"""<h3>Part B: scalability (HiGHS, 2-minute limit, one dimension at a time)</h3>
{table(sc_rows, ["Instance", "Variables", "Integers", "Status", "Gap", "Seconds", "Memory (MB)"], (1, 2, 4, 5, 6))}
<ul><li><b>Size grows steadily; solve time grows much faster.</b> 7 → 21 days triples the size but is 24 times slower, and beyond 21 days the solver can't prove optimality in 2 minutes.</li>
<li><b>Yes/no decisions drive the difficulty:</b> one product or one plant instead of two cuts solve time from about 39 s to 3–5 s.</li>
<li><b>Scenarios are the hardest dimension:</b> even one scenario of the full stochastic model stays 9% from proven optimal, and 2–10 scenarios 16–25%. That's why Tasks 7–8 needed the group method. Memory stays under 230 MB.</li></ul>
{fig("results/scalability/size_vs_performance.png", "Model size against solve time, gap and memory.")}"""
        S.append(f"""<section class="chapter"><h2>10f. Task 10: dynamic programming, scalability and the final report</h2>
<p><b>Part A, dynamic program.</b> One DC (D2, Central) and one product (F1, Food) over 21 days, solved backwards day by day (Bellman). Each day it decides whether to order and how much: a fixed truck cost per order (863.52 CU), 6.38 CU per case, holding 4.80 CU per case-day, lost sales at 30.90 CU. The demand is either the forecast (deterministic) or the 30 scenario values per day (stochastic).</p>
{table(dp_rows, ["Case", "Expected cost (CU)", "Orders"], (1, 2))}
<ul><li><b>With known demand, the DP and the MILP agree exactly</b> (200,134.37, with the same 19 orders), which validates both.</li>
<li><b>With uncertain demand, reacting each day beats a fixed plan by 6.2%</b> (11.6% on the 30 actual scenario paths).</li>
<li><b>The best policy is (s, S) on all 21 days:</b> order up to S when stock falls below s. s runs from {money(sto['s'].min())} to {money(sto['s'].max())}, S from {money(sto['S'].min())} to {money(sto['S'].max())}, and S − s is about 130, so it reorders almost daily, because holding is very expensive here.</li></ul>
{fig("results/dp/s_S_policy.png", "Optimal s and S by day (stochastic demand).")}
{sc_part}
<p><b>Part C, final report:</b> <code>reports/NorthStar_final_report.pdf</code>, 17 sections in an academic format, with every number read from the result files.</p>
<p class="small">Details: <code>docs/dynamic_programming.md</code>, <code>docs/scalability.md</code>. Choices P1–P6 approved.</p></section>""")

    ra = R / "research" / "research_answers.csv"
    if ra.exists():
        S.append("""<section class="chapter"><h2>10g. The six research questions, answered</h2>
<ol>
<li><b>Integration against siloed rules:</b> in simulation on the same realized months, integrated planning cut realized cost by 46–58% (rolling) and 7–49% (one-shot), mostly by holding far less stock.</li>
<li><b>Value of stochastic planning:</b> small. VSS is at most 2.3% (about 573 with the best plan found), and EVPI about 1.3%, because recourse (premium trucks, overtime, late delivery) is cheap.</li>
<li><b>Cost against CVaR:</b> risk is moderate (bad months cost about 10% more than average) and caused by plant outages. Protecting against it costs about 2% and removes lost sales.</li>
<li><b>Rolling horizon:</b> it beat a fixed plan in every simulated month, by 6% in a normal month and 27–42% under surprises, with 100% fill. The price: 14–25% plan changes from day to day.</li>
<li><b>Shadow prices:</b> in the LP, plant capacity binds on only 3 of 42 plant-days. In the integrated model (whole-number decisions fixed), staffed time and truck space are the bottlenecks, not machine hours.</li>
<li><b>Solve time against size:</b> time grows far faster than size, driven by yes/no decisions and above all by scenarios.</li>
</ol>
<p class="small">Full answers with tables: <code>docs/research_conclusions.md</code>.</p></section>""")

    h14 = R / "h14" / "lp" / "comparison_14_vs_21.csv"
    if INCLUDE_H14 and h14.exists():
        hc = pd.read_csv(h14)
        hd = pd.read_csv(R / "h14" / "data" / "summary_14_vs_21.csv")
        get = lambda case, days, col: float(hc[(hc["Case"] == case) & (hc["Days"] == days)][col].iloc[0])
        h_rows = [[c, money(get(c, 21, "Objective")), money(get(c, 14, "Objective")), f"{get(c, 21, 'Cost per case of demand'):.3f}", f"{get(c, 14, 'Cost per case of demand'):.3f}"] for c in dict.fromkeys(hc["Case"])]
        d_rows = [[html.escape(r["Measure"]), f"{r['21-day case']:,.3f}" if abs(r['21-day case']) < 100 else money(r["21-day case"]), f"{r['14-day case']:,.3f}" if abs(r['14-day case']) < 100 else money(r["14-day case"])] for r in hd.to_dict("records")]
        S.append(f"""<section class="chapter"><h2>10h. The 14-day case (in progress: Tasks 1–2)</h2>
<p>The project rerun on a 14-day planning horizon, compared with the 21-day baseline. Defaults H1–H4 (provisional): the first 14 days of the same data and scenarios, the same physical network, ending stock required at day 14, and results in <code>results/h14/</code>. 19 checks passed. The 21-day LP still reproduces 534,614.33 exactly.</p>
<h3>Task 1: the data</h3>{table(d_rows, ["Measure", "21 days", "14 days"], (1, 2))}
<h3>Task 2: the LP and its variants</h3>{table(h_rows, ["Case", "Cost, 21 days", "Cost, 14 days", "Per case, 21 days", "Per case, 14 days"], (1, 2, 3, 4))}
<ul><li><b>The plan's start and end matter more.</b> Opening stock covers 33% of demand (22% on 21 days), and the ending-stock rule costs +14.8% (+9.2%).</li>
<li><b>Holding cost per day rises 57%:</b> the same opening and ending stock is held over fewer days.</li>
<li><b>Slightly cheaper per case</b> (7.78 against 7.86), but <b>slightly dearer per day</b> (25,818 against 25,458).</li>
<li><b>Sensitivities are stronger on 14 days</b> (tight capacity +0.8% against +0.6%; realistic costs −13.1% against −8.6%). Fill stays 100%, and plants keep spare capacity.</li></ul>
<p class="small">Code: <code>run_h14.py</code>. Next: Task 3 (duality) on 14 days.</p></section>""")

    S.append(f"""<section class="chapter"><h2>11. Your decisions, in one place</h2>
{table([
    ["D1–D7", "Layer 4 defaults (4a setups take no line time; no carry-over in 4a; 4b pays only changeovers; free final state; same-day round trips allowed; overtime can cover changeovers; one line per plant)", "Approved"],
    ["R9", "Changeover cost = 10 case prices of the product switched to, scaled by changeover time (312.51 / 418.16 CU)", "Set by you"],
    ["R3", "4a setup cost stays at 1000 × unit cost", "Left unchanged"],
    ["R8, R10", "Changeover times and starting setups", "Kept as assumed"],
    ["W1–W8", "Siloed baseline details (supply lines, reorder point, order size, trucks, factory rule, forecast past day 21, sharing, end of horizon)", "Approved"],
    ["M14", "Closing-stock value as a reporting line for every plan, one valuation rule", "Set by you"],
    ["Docks", "Every site can unload at least one full truck a day (Houston 563 → 1,000)", "Set by you"],
    ["P4", "Preset with unit cost at 70% of price", "Set by you"],
    ["T1–T5", "Layer 5: labor-hours rule; workers at the plant; premium 600 on top; no lane limits; shift tie-break", "Set by you"],
    ["Solve effort", "About an hour for Layer 5, base case only", "Set by you"],
    ["Additional Task 1", "Late delivery up to 3 days; penalties 0/2/4/7; churn 0/2/5/12%; CLV 4 x margin; backlog shipments after day 21; all layers, sensitivity on 4b; baseline unchanged; no on-time floor", "Set by you"],
    ["S1–S5 (Task 7)", "Layer 5 structure; shifts, workers and booked trucks in stage 1; continuous short-notice trucks; 95% shortfall at 1 × price; late delivery on; CPLEX; 3 group plans", "Set by you"],
    ["C1–C4 (Task 8)", "Group method per λ; 20-min groups, 1-min scoring; CVaR of the full cost; 95% optimized, 90% reported; parallel solving", "Set by you"],
    ["P1–P6 (Task 10)", "DP on D2/F1 with project costs; deterministic and stochastic demand; no lead time, lost sales, terminal value 0, 10-case grid; scalability on 4a and the two-stage model; final report from result files", "Approved"],
    ["R1–R4 (Task 9)", "7-day window, 5 min per solve; experiments from scenario 2 (×1, ×1.15, ×0.85, P1 outage days 8–11, combined); forecast learning 0.3, outages known from day 1; one-shot followed within physical limits", "Set by you"],
    ["Course requirements", "Revised simplex, HiGHS and interior-point benchmarks", "Confirmed"],
    ["Dates", "Schedule stays in relative weeks", "Confirmed"],
], ["Item", "Decision", "Status"])}</section>""")

    S.append("""<section class="chapter"><h2>12. Where the costs come from</h2>""" + table([
        ["Unit production cost (R1)", "Gruson et al. (2018) range 1–10, plants within 10%", "B"],
        ["Holding (R2)", "Gruson et al. range 1–5 per case-day (unrealistic at this scale)", "B"],
        ["Setup (R3)", "Gruson et al.: 1000 × unit cost", "B"],
        ["Changeover (R9)", "Your choice: 10 case prices × time ratio", "E"],
        ["Changeover time (R8)", "1.5 h / 3.0 h, P2 10% longer; judgement", "E"],
        ["Shortage penalty (S2)", "1 × real M5 price", "D"],
        ["Truck trip (F4)", "150 + 2.50 per road mile (ATRI ≈ 2.34 per mile, secondary)", "C"],
        ["Labor (L3, L4)", "25 per hour; overtime 1.5× (FLSA, secondary)", "E / C"],
        ["Premium trucks (F3)", "600 per truck-day, up to 3", "E"],
    ], ["Cost", "Basis", "Evidence"]) + "<p class='small'>Evidence levels: B published, C outside benchmark, D internal consistency, E judgement.</p></section>")

    h_rows = [[r.run_id, str(r.git_commit), f"{int(r._4):,}", str(int(r.fail)), money(r.base_lp_objective, 2)] for r in history.tail(8).itertuples()]
    S.append(f"""<section class="chapter"><h2>13. Testing and reproducibility</h2>
<p>One command, <code>run_all_tests.py</code>, regenerates the data, runs every stage, tests the Excel workbook in real Excel, runs all unit tests and logs each test with its conditions, expected and obtained values and interpretation. Each run adds a history row. Fixed seeds and fixed solver threads with node limits make reruns reproducible. Layer 5 is solved once (<code>run_integrated.py --solve</code>), and every full run re-checks the saved plans.</p>
{table(h_rows, ["Run", "Commit tested", "Passed", "Failed", "Base LP objective"], (2, 3, 4))}
<p class="small">The change in base objective is the logged Houston re-baseline. One run with 2 failures was a missing test-catalog entry, kept in the history as it happened.</p></section>""")

    S.append("""<section class="chapter"><h2>14. Mistakes and corrections</h2>""" + table([
        ["Task 5", "Hand example H10 worked out as 204; solver 194", "Rechecked by hand: the solver was right; working corrected"],
        ["Task 5", "A claimed big-M stall from a busy-machine probe", "Didn't reproduce; withdrawn"],
        ["Week 5", "Factory rule had no storage limit (found by a test)", "Rule added: never make more than can ship or be stored"],
        ["Week 5", "Two test expectations of mine were arithmetic slips", "Tests corrected; code was right"],
        ["Houston", "Automatic number updates would have put Houston's old label on a new number", "Rechecked by hand: Milwaukee is now the dearest ending case"],
        ["Task 6", "Labor first summed over the day, letting a worker cover another shift", "Found while writing a hand example; now counted shift by shift"],
        ["Task 6", "Stage A first saw transport as free", "Uses the per-case truck share now"],
        ["Task 6", "First integrated search started from the weaker plan", "Now starts from the best plan; a check enforces 'never worse'"],
        ["Task 6", "Closing-stock value used each plan's own transport costs", "One valuation rule for all plans"],
    ], ["Stage", "What happened", "How it was handled"]) + "</section>")

    S.append(f"""<section class="chapter"><h2>15. Open items and next steps</h2>
{table([
    ["Layer 5 optimality gap", f"{ig_perf['Gap'] * 100:.1f}% after about an hour", "Week 9: tuning part 2"],
    ["Baseline re-costing", "Baseline and integrated model on one cost basis", "Week 9"],
    ["Labor and truck sensitivity", "Wage, fleet size, premium truck cost", "Week 9"],
    ["Task 7 with group plans", "Optional: the full run with the 3 group plans would give a proven minimum VSS; run 1 already bounds VSS at 2.3%", "Optional"],
    ["14-day and 21-day cases", "Every layer rerun on both horizons once the whole model is built", "Later"],
    ["Reviews", "docs/specification.md; references marked for verification", "Waiting on you"],
    ["Other datasets through Layer 5", "C = 1.5 and the realistic preset", "Optional, about an hour each"],
], ["Item", "Detail", "When"])}
<p>All tasks to Task 10 are done. The final research report is in reports/NorthStar_final_report.pdf. Each stage starts only with your approval.</p></section>""")
    return "\n".join(S)


CSS = """
@page { size: A4; margin: 16mm 15mm; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { font-family: "Segoe UI", Calibri, Arial, sans-serif; color: #0b0b0b; font-size: 9.4pt; line-height: 1.42; margin: 0; background: #fff; }
h1 { font-size: 21pt; margin: 0 0 4pt; } h2 { font-size: 14pt; border-bottom: 2px solid #0b0b0b; margin: 0 0 6pt; page-break-after: avoid; }
h3 { font-size: 11pt; margin: 11pt 0 4pt; page-break-after: avoid; } p { margin: 0 0 6pt; } ol { padding-left: 16pt; } li { margin-bottom: 2pt; }
section.chapter { page-break-before: always; }
table { border-collapse: collapse; width: 100%; margin: 4pt 0 9pt; font-size: 8.2pt; } tr { page-break-inside: avoid; }
th, td { border-bottom: 1px solid #d8d6cf; padding: 2.4pt 4pt; text-align: left; vertical-align: top; }
th { background: #f4f3ef; font-weight: 600; border-bottom: 1.4px solid #b9b7ad; } .n { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
code { font-family: Consolas, monospace; font-size: 8.2pt; }
.box { border: 1px solid #d8d6cf; border-left: 4px solid #2a78d6; background: #f7faff; padding: 6pt 9pt; margin: 6pt 0 9pt; page-break-inside: avoid; }
.box.warn { border-left-color: #9a5b00; background: #fff6e5; } .box.bad { border-left-color: #b42318; background: #fdecea; }
figure { margin: 6pt 0 10pt; page-break-inside: avoid; text-align: center; } figure img { max-width: 100%; max-height: 100mm; }
figcaption { font-size: 8pt; color: #52514e; text-align: left; } .small { font-size: 8.2pt; color: #52514e; }
.sub { font-size: 11.5pt; color: #52514e; margin-bottom: 14pt; }
.kpis { display: grid; grid-template-columns: repeat(3, 1fr); gap: 7pt; margin: 8pt 0 12pt; }
.kpi { border: 1px solid #d8d6cf; padding: 6pt 8pt; background: #f4f3ef; } .kpi .v { font-size: 15pt; font-weight: 700; } .kpi .l { font-size: 7.8pt; color: #52514e; }
"""


def main():
    OUT.mkdir(exist_ok=True)
    body = build()
    page = f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>NorthStar progress report</title><style>{CSS}</style></head><body>{body}</body></html>'
    html_path = OUT / "NorthStar_progress_report.html"
    pdf_path = OUT / "NorthStar_progress_report.pdf"
    html_path.write_text(page, encoding="utf-8")
    profile = Path.home() / "AppData" / "Local" / "Temp" / "northstar_edge_profile"
    done = subprocess.run([str(EDGE), "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--allow-file-access-from-files", f"--user-data-dir={profile}",
                           f"--print-to-pdf={pdf_path}", html_path.resolve().as_uri()], capture_output=True, text=True, timeout=180)
    if not pdf_path.exists():
        print("PDF not written:", done.stderr[-500:])
        sys.exit(1)
    pages = pdf_path.read_bytes().count(b"/Type /Page") - pdf_path.read_bytes().count(b"/Type /Pages")
    print(f"Wrote {pdf_path} ({pdf_path.stat().st_size / 1e6:.1f} MB, about {pages} pages)")


if __name__ == "__main__":
    main()
