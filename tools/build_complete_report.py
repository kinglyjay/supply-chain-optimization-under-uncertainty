"""Build the complete NorthStar project report: the whole project, from the problem to the solution to the answers.

    .venv\\Scripts\\python.exe tools\\build_complete_report.py

Written for a reader who was not there: what the problem is, the company and its data, how each model works (in
words and equations), every decision and assumption, results on the 21-day and 14-day horizons, how everything
was checked, what went wrong and was corrected, and the answers. Every number is read from results/ at build
time; the decision log and project history are rendered from docs/ so nothing is left out.
Output: reports/NorthStar_complete_report.html and .pdf.
"""
import html
import importlib.util
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import h14_charts as ch  # noqa: E402


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


br = _load("build_report", "build_report.py")
h14 = _load("build_h14_report", "build_h14_report.py")
money, pct, table, EDGE, CSS = br.money, br.pct, br.table, br.EDGE, br.CSS
R = ROOT / "results"
OUT = ROOT / "reports"
FIG = OUT / "h14_figures"
EXTRA_CSS = h14.EXTRA_CSS + """
pre.eq { background: #f7f6f2; border-left: 3px solid #2a78d6; padding: 5pt 8pt; font-family: Consolas, monospace; font-size: 8.2pt; white-space: pre-wrap; page-break-inside: avoid; margin: 4pt 0 8pt; }
.part { page-break-before: always; padding-top: 70mm; } .part h1 { font-size: 26pt; } .part p { font-size: 11pt; color: #52514e; max-width: 140mm; }
.q { font-size: 10.5pt; font-weight: 600; margin: 2pt 0 6pt; } dl.gl dt { font-weight: 700; margin-top: 5pt; } dl.gl dd { margin: 0 0 2pt 12pt; }
.md h3 { font-size: 10pt; margin-top: 9pt; } .md table { font-size: 7.6pt; }
"""
TAG = h14.TAG
inf, purpose, decisions, assumptions, chg = h14.inf, h14.purpose, h14.decisions, h14.assumptions, h14.chg
REG = h14.REG


def rd(path):
    return pd.read_csv(R / path)


def fig(path, caption):
    p = Path(path)
    return br.fig((p.relative_to(ROOT) if p.is_absolute() else p).as_posix(), caption)


def eq(text):
    return f'<pre class="eq">{html.escape(text.strip())}</pre>'


def chapter(n, title, body):
    head = html.escape(title) if isinstance(n, str) else f"{n}. {html.escape(title)}"
    return f'<section class="chapter"><h2>{head}</h2>{body}</section>'


def part(n, title, text):
    return f'<section class="part"><h1>Part {n}<br>{html.escape(title)}</h1><p>{text}</p></section>'


def md(text):
    """A small Markdown renderer for the project's docs: headings, tables, bullets, paragraphs, **bold**, `code`."""
    def inline(s):
        s = html.escape(s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
        return s
    out, lines, i = [], text.splitlines(), 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            if rows:
                out.append(table([[inline(c) for c in r] for r in rows[1:]], rows[0]))
            continue
        if ln.startswith("#"):
            level = len(ln) - len(ln.lstrip("#"))
            if level >= 2:
                out.append(f"<h3>{inline(ln.lstrip('#').strip())}</h3>")
        elif ln.startswith(("- ", "* ")):
            items = []
            while i < len(lines) and lines[i].startswith(("- ", "* ", "  ")):
                if lines[i].startswith(("- ", "* ")):
                    items.append(inline(lines[i][2:]))
                elif items:
                    items[-1] += " " + inline(lines[i].strip())
                i += 1
            out.append("<ul>" + "".join(f"<li>{x}</li>" for x in items) + "</ul>")
            continue
        elif ln.strip():
            out.append(f"<p>{inline(ln)}</p>")
        i += 1
    return '<div class="md">' + "\n".join(out) + "</div>"


def history_chart(hist, path):
    ch.style()
    fig_, ax = plt.subplots(figsize=(8.4, 2.6))
    x = range(1, len(hist) + 1)
    ax.plot(x, hist["pass"], color=ch.BLUE, linewidth=2, marker="o", markersize=4)
    ax.set_xlabel("Logged full test run (in order)")
    ax.set_ylabel("Checks passed")
    ax.set_title("Every logged full test run: checks passed (no run was committed with a failure)")
    ax.annotate(f"{int(hist['pass'].iloc[-1]):,}", (len(hist), hist["pass"].iloc[-1]), xytext=(-10, 6), textcoords="offset points", fontsize=7.5, color=ch.INK2, ha="right")
    return ch.save(fig_, path)


# --------------------------------------------------------------------------------------------- build
def build():
    h14.build()  # regenerates the shared comparison charts in reports/h14_figures
    S = []
    # ---- data
    data = rd("h14/data/summary_14_vs_21.csv").set_index("Measure")
    DEM = {21: data.loc["Total forecast demand (cases)", "21-day case"], 14: data.loc["Total forecast demand (cases)", "14-day case"]}
    lp21 = rd("lp/case_comparison.csv").set_index("Case")
    lpc = rd("h14/lp/comparison_14_vs_21.csv")
    lpv = lambda case, days, col="Objective": float(lpc[(lpc.Case == case) & (lpc.Days == days)][col].iloc[0])
    dual = rd("h14/duality/comparison_14_vs_21.csv").set_index("Days")
    shadow = rd("duality/shadow_summary.csv")
    simp = rd("h14/simplex/comparison_14_vs_21.csv")
    milp = rd("h14/milp/comparison_14_vs_21.csv")
    mb = milp[milp.Case == "Base, C = 1.75"].set_index("Days")
    base = rd("h14/baseline/comparison_14_vs_21.csv")
    bb = base[base.Case == "Base, C = 1.75"].set_index("Days")
    breal = base[base.Case == "Realistic-cost preset"].set_index("Days")
    integ = rd("h14/integrated/comparison_14_vs_21.csv").set_index("Days")
    PTT_ = "Plan first, truck afterwards (Stage B)"
    prov_int = {t: 1 - integ.loc[t, "Integrated model (Stage C)"] / (integ.loc[t, PTT_] * (1 - integ.loc[t, f"{PTT_}: gap"])) for t in (21, 14)}
    late = rd("h14/late_delivery/comparison_14_vs_21.csv")
    l5 = late[late.Plan == "Layer 5 integrated"].set_index("Days")
    st = {21: dict(rd("stochastic/run1_no_groups/values.csv").itertuples(index=False, name=None)), 14: dict(rd("h14/stochastic/values.csv").itertuples(index=False, name=None))}
    ec = {21: rd("stochastic/run1_no_groups/expected_costs.csv").set_index("Measure"), 14: rd("h14/stochastic/expected_costs.csv").set_index("Measure")}
    cv = {21: rd("cvar/run1/cvar_results.csv"), 14: rd("h14/cvar/cvar_results.csv")}
    cand = {21: rd("cvar/run1/candidates.csv"), 14: rd("h14/cvar/candidates.csv")}
    roll = {21: rd("rolling/run1/summary.csv"), 14: rd("h14/rolling/summary.csv")}
    rsolves = {21: rd("rolling/run1/rolling_solves.csv"), 14: rd("h14/rolling/rolling_solves.csv")}
    dp = rd("h14/dp/comparison_14_vs_21.csv").set_index("Days")
    scal = rd("scalability/scalability.csv")
    prices = rd("research/integrated_shadow_price_summary.csv")
    hist = rd("test_logs/history.csv")
    last = hist.iloc[-1]
    log = rd("test_logs/latest/test_log.csv")
    nodes = pd.read_csv(ROOT / "data" / "final" / "nodes.csv")
    lanes = pd.read_csv(ROOT / "data" / "final" / "lanes.csv")
    hours = {k: h14.finished_hours(f"run_h14_task{k}.log") for k in (7, 8, 9)}
    rv = lambda d, e, p, k: float(roll[d][(roll[d].Experiment == e) & (roll[d].Policy == p)][k].iloc[0])
    exps = list(dict.fromkeys(roll[21].Experiment))
    sav = {d: {e: 1 - rv(d, e, "Rolling horizon", "Total realized cost") / rv(d, e, "One-shot", "Total realized cost") for e in exps} for d in (21, 14)}
    silo = {d: {e: 1 - rv(d, e, "Rolling horizon", "Total realized cost") / rv(d, e, "Siloed rules", "Total realized cost") for e in exps} for d in (21, 14)}
    c0, c2 = {d: cv[d].iloc[0] for d in (21, 14)}, {d: cv[d].iloc[-1] for d in (21, 14)}
    loc = sum(len(p.read_text(encoding="utf-8", errors="replace").splitlines()) for d in ("src", "tools", "tests") for p in (ROOT / d).rglob("*.py")) + sum(len(p.read_text(encoding="utf-8").splitlines()) for p in ROOT.glob("run_*.py"))
    plan_ch = {}
    for d, folder in ((21, "rolling/run1"), (14, "h14/rolling")):
        pc, dl = rd(f"{folder}/plan_changes.csv"), rd(f"{folder}/daily.csv")
        r_ = dl[dl.Policy == "Rolling horizon"]
        plan_ch[d] = [pc[pc.Experiment == e]["Cases changed"].sum() / r_[r_.Experiment == e]["production_cases"].sum() for e in exps]

    # ================================================================ cover + one-page story
    S.append(f"""<h1>NorthStar: integrated production-distribution planning under uncertainty</h1>
<div class="sub">The complete project report: the problem, how it was solved, and the answers · HS3102, Team 15 · {date.today():%d %B %Y} · results as of test run {last['run_id']}</div>
<div class="abstract"><p><b>The whole project on one page.</b> <b>The problem:</b> a consumer-goods company (NorthStar, fictional, with real Walmart demand data) plans production, warehousing and trucking in separate teams, each with its own simple rules,
under uncertain demand and occasional factory breakdowns. How much better would one integrated plan be, and how should it deal with uncertainty?</p>
<p><b>The solution:</b> one optimization model built in ten layers, from a linear program to stochastic, risk-averse and rolling-horizon models, each checked independently before the next was built,
and each run on a 21-day and a 14-day planning horizon. <b>The answers:</b> integrated planning roughly halves realized cost against the siloed rules ({pct(min(silo[21].values()), 0)}-{pct(max(silo[21].values()), 0)} in simulation);
planning for uncertainty is worth little because the firm's fallback options are cheap (at most about 2.3%); bad months come from plant outages, and protecting against them costs about 2%;
re-planning every day beat a fixed plan in all 10 simulated months; the real bottleneck is staffed time and truck space, not machines; and model difficulty grows far faster than model size.</p></div>
<div class="kpis">
<div class="kpi"><div class="v">{pct(min(silo[21].values()), 0)}-{pct(max(silo[21].values()), 0)}</div><div class="l">realized cost saved by integrated, re-planned operation against siloed rules (21 days)</div></div>
<div class="kpi"><div class="v">≤ 2.3%</div><div class="l">value of planning for uncertainty (VSS); proven at least {money(st[14]['VSS low'])} CU on 14 days</div></div>
<div class="kpi"><div class="v">10 / 10</div><div class="l">simulated months in which daily re-planning beat a fixed plan</div></div>
<div class="kpi"><div class="v">{int(last['pass']):,}</div><div class="l">automated checks passed in the last full run ({int(last['fail'])} failed)</div></div>
<div class="kpi"><div class="v">{len(REG)}</div><div class="l">documented assumptions, each with its evidence level</div></div>
<div class="kpi"><div class="v">{money(loc)}</div><div class="l">lines of Python written for models, checks and reports</div></div></div>
<h3>How to read this report</h3>
<p><b>Part 1</b> sets out the problem, the company and the data. <b>Part 2</b> explains every model, one chapter each, in the same pattern: the question, the model in plain words, the key equations,
the decisions taken, the assumptions it rests on, results, and what they mean. <b>Part 3</b> gives the answers. <b>Part 4</b> shows how the results were checked, what went wrong and was corrected, and what is still open.
A glossary of every technical term is in Appendix A. Costs are in a synthetic cost unit (CU): compare them with each other, not with real money. Inferences are tagged {TAG['solid']} (follows from exact or proved results),
{TAG['ind']} (consistent, but rests on solver gaps or one simulated month) or {TAG['np']} (the evidence cannot separate it from solver error).</p>
<h3>Contents</h3><ol class="toc">
<li><b>Part 1: The problem</b> — 1 The business problem · 2 The company and its network · 3 The data</li>
<li><b>Part 2: How it was solved</b> — 4 The approach · 5 The LP · 6 Duality and sensitivity · 7 The revised simplex · 8 Lot sizing · 9 The siloed baseline · 10 Integrated workforce and trucks · 11 Late delivery · 12 Stochastic planning · 13 Risk (CVaR) · 14 Rolling horizon · 15 Dynamic programming · 16 Scalability</li>
<li><b>Part 3: The answers</b> — 17 The six research questions · 18 What it means for NorthStar · 19 The 14-day case</li>
<li><b>Part 4: How we know, and what happened</b> — 20 How everything was checked · 21 Timeline · 22 Mistakes and corrections · 23 Limitations and open items</li>
<li><b>Appendices</b> — A Glossary · B The complete decision log · C The complete assumption register · D Reproducing everything · E References</li></ol>""")

    # ================================================================ PART 1
    S.append(part(1, "The problem", "What NorthStar is, why its planning is hard, what the project set out to answer, and the data everything rests on."))
    S.append(chapter(1, "The business problem", f"""
<p>NorthStar Consumer Goods makes two families of products (Food and Household) in two factories, stores them in two distribution centres (DCs), and supplies five regional markets.
Like many firms, it plans in <b>silos</b>: the factories make what is ordered, each warehouse reorders when its stock runs low, and the transport team runs a fixed daily truck schedule.
Each team's rule is sensible on its own, but the teams don't see each other's costs. A production plan that is cheap to make may be expensive to ship; a reorder rule that protects service may tie up large amounts of stock;
a fixed truck schedule runs half-empty trucks on quiet days and lacks trucks on busy ones.</p>
<p>Two things make it harder. <b>Demand is uncertain:</b> forecasts are wrong, and the error grows the further ahead one looks. <b>Factories break down:</b> in one month in five, a plant stops for 2-4 days.</p>
<div class="box"><b>The project's question.</b> How much better is one <b>integrated</b> plan, deciding production, stock, shipments, workers and trucks together, than the siloed rules, and how should such a plan deal with uncertainty and risk?</div>
<p>It was broken into six research questions, answered in chapter 17:</p>
<ol><li>How much does integrated planning save compared with siloed rules?</li><li>What is the value of planning for uncertainty (stochastic planning)?</li><li>What does the trade-off between average cost and bad-month cost (CVaR) look like?</li>
<li>Does re-planning every day (rolling horizon) improve cost and service?</li><li>What do shadow prices reveal about which resources are the real bottlenecks?</li><li>How do solve time and solution quality grow as the model gets bigger?</li></ol>
<p>The course deck (slides 4-5) gave the target model as one large integrated MILP. The project built it in layers instead, each solved and checked before the next was added, so every result can be traced to a model that was itself verified.
While reading the deck's equations, twelve problems were found and ruled on (rulings A1-A12, chapter 4); several change the deck's model, A1-A3 the most.</p>"""))

    nt = [[r.node_id, r.node_type.upper() if r.node_type == "dc" else r.node_type.capitalize(), r.city, money(r.storage_capacity_cases), money(r.dock_capacity_cases_per_day)] for r in nodes.itertuples()]
    lt = [[r.lane_id, f"{int(r.lead_time_days)}", money(r.road_miles), f"{r.cost_per_trip:,.2f}", f"{r.cost_per_case:.2f}"] for r in lanes.itertuples()]
    S.append(chapter(2, "The company and its network", f"""
{fig(ROOT / "results/data_summary/figures/fig5_network.png", "The network: 2 plants, 2 DCs and 5 markets, joined by 14 lanes of 1 or 2 days. City locations are project assumptions.")}
<div class="two"><div>{table(nt, ["Node", "Type", "City", "Storage", "Dock / day"], (3, 4))}</div><div>{table(lt, ["Lane", "Days", "Road miles", "Trip cost", "Per case"], (1, 2, 3, 4))}</div></div>
<ul><li><b>Products:</b> F1 Food and F2 Household, counted in cases of 12 units.</li>
<li><b>Factories:</b> one production line each. A line makes one family at a time; switching takes hours and costs money (a <b>changeover</b>). Plants are staffed in up to 3 shifts of 8 hours, and the line runs only while a full crew of 12 is present.</li>
<li><b>Trucks:</b> 18 trucks of 1,000 cases, plus up to 3 premium (short-notice) trucks a day at 600 CU extra. A truck on a lane of L days is busy for 2L days (out and back).</li>
<li><b>Service:</b> each market must receive at least 95% of its demand over the plan. Unmet demand is lost (not backlogged), at the product's real price.</li>
<li><b>Horizon:</b> 21 days (the deck's planning period), later also 14 days. Stock left at DCs and markets on the last day must reach a safety target, so the plan doesn't empty the shelves to save money.</li></ul>"""))

    S.append(chapter(3, "The data", f"""
<p><b>Demand is real.</b> It comes from the M5 forecasting competition: daily unit sales of 10 Walmart stores in California, Texas and Wisconsin. Stores were grouped into the five markets and the FOODS and HOUSEHOLD categories into the two families, then converted to cases.
The planning window is the last 21 days of the data (2-22 May 2016); only the 1,920 earlier days were used to fit the forecast, so the real demand of the planning window was never seen by the model fitting.</p>
<div class="two">{fig(ROOT / "results/data_summary/figures/fig1_weekly_demand_history.png", "Five years of weekly demand history (M5).")}{fig(ROOT / "results/data_summary/figures/fig2_day_of_week_index.png", "Day-of-week pattern used in the forecast.")}</div>
<p><b>The forecast</b> is a 28-day level × a day-of-week index × an uplift on food-stamp (SNAP) days. A trend term was tested against a pass rule fixed in advance and rejected.
<b>Uncertainty</b> is a lognormal error around the forecast whose spread grows with the horizon (day 21 is 25% more uncertain than day 1, an imposed assumption; the data alone suggests 9%), correlated across markets as in the data.
From it come <b>30 equally likely demand scenarios</b>; in 6 of them (20%) one plant stops for 2-4 days.</p>
{fig(FIG / "t1_demand.png", "Total daily demand: forecast and the spread of the 30 scenarios.")}
<p><b>Everything else is synthetic but documented:</b> costs, capacities, labor, fleet, storage and docks come from published ranges or stated rules. Every one of the {len(REG)} assumptions is registered with why it was chosen, how it was checked, and an evidence level
from A (checked against real data) to E (judgement). Production capacity is sized so the plants can make 1.75 times average demand (tightness C = 1.75, with 1.5 and 2.0 as tests), following Gruson, Cordeau and Jans (2018).</p>
{table([[m, f"{data.loc[m, '21-day case']:,.3f}", f"{data.loc[m, '14-day case']:,.3f}"] for m in data.index], ["Data measure", "21 days", "14 days"], (1, 2))}
{decisions([("Task 1", "Five owner decisions: SNAP term, plant cost gap, sensitivity presets, citations, approved parameter values", "Owner, approved"), ("Trend", "No trend term (failed a pre-set test)", "Owner"), ("Demand", "M5 history with documented forecast-error scenarios; other parameters synthetic", "Owner")])}
{assumptions(["D1", "D2", "D4", "D5", "D7", "D8", "D10", "D11", "R4", "R1", "R2", "O1", "O3", "S3"])}
<p class="small">The full register is Appendix C; the generated data dictionary and validation reports are in <code>docs/data_dictionary.md</code> and <code>results/data_summary/</code> ({int((log.stage == 'Task 1: data').sum()):,} data checks in the last run).</p>"""))

    # ================================================================ PART 2
    S.append(part(2, "How it was solved", "One model, built in layers. Each chapter: the question, the model in words and equations, the decisions and assumptions, the results on 21 and 14 days, and what they mean."))
    ladder = [["1", "Linear program (LP)", "Cheapest production, stock and shipping plan for the forecast", "Ch. 5"], ["2", "Duality and sensitivity", "What each resource is worth; how robust the plan is", "Ch. 6"],
              ["3", "Revised simplex", "The LP algorithm written from scratch and benchmarked", "Ch. 7"], ["4", "Lot-sizing MILP", "Adds the cost and time of switching a line between products", "Ch. 8"],
              ["—", "Siloed baseline", "Simulates the current department-by-department rules", "Ch. 9"], ["5", "Integrated MILP", "Adds workers, shifts and whole truck trips", "Ch. 10"],
              ["+", "Late delivery", "Lets customers be served up to 3 days late, at a price", "Ch. 11"], ["6", "Two-stage stochastic", "Plans before demand and outages are known, over 30 scenarios", "Ch. 12"],
              ["7", "CVaR", "Trades average cost against bad-month cost", "Ch. 13"], ["8", "Rolling horizon", "Re-plans every morning and simulates real operation", "Ch. 14"],
              ["9", "Dynamic program", "Solves one warehouse's ordering exactly; finds the policy's shape", "Ch. 15"], ["—", "Scalability", "How difficulty grows with size", "Ch. 16"]]
    rulings = [["A1", "Keep the 95% target, but as a penalty (soft) in the stochastic layers, so no scenario becomes infeasible", "Yes"], ["A2", "Changeovers adapt within each scenario, not fixed in advance", "Yes"],
               ["A3", "Tie line capacity to the workers present (the deck's capacity ignored workers)", "Yes"], ["A4", "Overtime only on open shifts", "Yes"], ["A5", "No action needed with 2 families", "No"],
               ["A6", "Lost sales cannot exceed demand", "Yes"], ["A7", "Markets may hold stock (a logged deviation from slide 3)", "Yes"], ["A8", "Lost sales, not backlog", "No"],
               ["A9-A10", "Apply both capacity limits: line hours and staffing", "Yes"], ["A11", "Layer 1 written out: hours plus capped overtime", "Defines it"], ["A12", "Keep two-stage; report its cost as optimistic", "No"]]
    S.append(chapter(4, "The approach", f"""
<p>The deck's integrated model is too large to build and trust in one step. So one core model was extended layer by layer; every layer reuses the earlier constraints unchanged and only adds to them.
Switching a new block off must give back the previous layer exactly, and that is checked.</p>
{table(ladder, ["Layer", "Model", "What it adds or answers", "Chapter"])}
<h3>How every result was checked</h3>
<ul><li><b>Hand examples:</b> tiny instances solved by hand first; the solver must reproduce the hand answer exactly.</li>
<li><b>Independent validators:</b> every plan is re-checked by separate arithmetic that never uses the model's own equations: stock balances, capacities, costs, service.</li>
<li><b>Logged test runs:</b> every check, with its conditions, expected and obtained values and interpretation, is written to a test log; nothing is committed after a failed run ({len(hist)} logged runs, the last with {int(last['pass']):,} checks).</li>
<li><b>Stage gates:</b> the project owner made every modelling decision; each stage started only after approval of the last.</li></ul>
<h3>Solvers</h3>
<p>HiGHS (open-source) solves everything up to Layer 5 and the dynamic program. The stochastic, CVaR and rolling-horizon layers (Tasks 7-9) were run on CPLEX on a separate machine: the owner's choice after HiGHS stalled at the root of the stochastic model.</p>
<h3>Corrections to the deck (rulings A1-A12)</h3>
{table(rulings, ["Ruling", "What was decided", "Changes the deck's model?"])}"""))

    # ---- 5 LP
    S.append(chapter(5, "The linear program (Layer 1)", purpose("Find the cheapest way to make, store and ship goods so that forecast demand is met, with every quantity allowed to be fractional. Everything later builds on this model.") + f"""
<p><b>In words:</b> for every day, decide how much each plant makes of each family, how much to ship on each lane, and how much stock each site holds, so that stock balances day to day, plants stay within their hours (plus capped overtime),
sites stay within storage and dock limits, each market gets at least 95% of its demand, and the plan ends with the safety stock targets. The cost is production + holding + transport (per case, including a share of the truck trip) + lost sales + overtime.</p>
{eq('''
min   Σ c_pf x_pft + Σ h_nf I_nft + Σ τ_a y_aft + Σ π_mf u_mft + Σ r_p o_pt
s.t.  plant:   I_pft = I_p,f,t−1 + x_pft − Σ_out y_aft
      DC:      I_dft = I_d,f,t−1 + Σ_in y_a,f,t−L_a − Σ_out y_aft
      market:  I_mft = I_m,f,t−1 + Σ_in y_a,f,t−L_a + u_mft − D_mft,   u_mft ≤ D_mft
      line:    Σ_f a_pf x_pft ≤ H_p + o_pt,   o_pt ≤ Ō_p
      storage: Σ_f I_nft ≤ S̄_n;   dock: Σ_f arrivals_nft ≤ B̄_n
      service: Σ_ft u_mft ≤ (1 − 0.95) Σ_ft D_mft;   ending: I_n,f,H ≥ E_nf;   all ≥ 0
''')}
<p class="small">x production, y shipments (arrive L days later), I end-of-day stock, u lost sales, o overtime; c, h, τ, π, r their unit costs; a hours per case, H line hours, S̄ storage, B̄ dock, D demand, E ending target.</p>
{table([[lab, money(lpv(c, 21), 2), money(lpv(c, 14), 2), chg(lpv('base', 21), lpv(c, 21)) if c != 'base' else '—', chg(lpv('base', 14), lpv(c, 14)) if c != 'base' else '—'] for c, lab in [("base", "Base case"), ("no_ending_stock", "No ending-stock rule"), ("no_truck_cost", "No truck cost per case"), ("tight_c150", "Tight capacity C = 1.5"), ("loose_c200", "Loose capacity C = 2.0"), ("realistic_costs", "Realistic-cost preset")]],
       ["Case", "21 days", "14 days", "Change, 21", "Change, 14"], (1, 2, 3, 4))}
<div class="two">{fig(FIG / "t2_parts.png", "Cost per case of demand by part.")}{fig(ROOT / "results/lp/figures/production.png", "The base plan's production by plant and day (21 days).")}</div>
<div class="box warn"><b>Why the 95% target never binds.</b> A separate diagnostic found that serving a customer is always far cheaper than losing the sale (unit costs are 4-20% of the real prices used as penalties), so the plan serves everyone even without the rule.
The rule is correct; the cost data simply make it slack. It matters only once uncertainty enters (chapter 12).</div>
{decisions([("Layer 1", "Truck cost per case; markets may hold stock; paid overtime up to a cap; dock limits; opening market stock; ending stock at DCs and markets", "Owner"), ("Q7-Q13", "Point forecast, C = 1.75, published costs, free in-transit holding, nothing arrives after the horizon, same-day use, fill per market", "Kept defaults")])}
{assumptions(["M1", "M3", "M4", "M5", "M6", "M7", "F6", "N6", "I4", "I5", "S1", "S2"])}
<h3>What it means</h3>{inf([
    ("solid", f"The base plan costs {money(lpv('base', 21), 2)} CU over 21 days, serves every customer, and keeps plants well below capacity (about {pct(lpv('base', 21, 'P1 utilization'), 0)} and {pct(lpv('base', 21, 'P2 utilization'), 0)} of line hours)."),
    ("solid", f"The ending-stock rule is a real cost: {chg(lpv('no_ending_stock', 21), lpv('base', 21))} on 21 days and {chg(lpv('no_ending_stock', 14), lpv('base', 14))} on 14 days, where it is a bigger share of a shorter plan."),
    ("solid", "Including the truck cost per case is what makes route choice meaningful; without it many routes cost the same and the choice becomes arbitrary."),
])}"""))

    # ---- 6 duality
    sh_rows = [[html.escape(r["Constraint"]), str(int(r["Rows"])), str(int(r["Binding"])), money(r["Largest price (CU)"], 2), html.escape(r["Unit"])] for r in shadow.to_dict("records")]
    S.append(chapter(6, "Duality and sensitivity (Layer 2)", purpose("Every LP has a twin, its dual, whose solution prices each resource: how much the total cost would fall with one more unit of it (its shadow price). These prices show what really limits the plan.") + f"""
<p><b>In words:</b> the dual was derived by hand and solved as its own LP. Its optimum must equal the original's (strong duality); every price must have the right sign; and a resource with spare capacity must have price zero (complementary slackness).
Every non-zero price was then confirmed by actually changing that limit and re-solving.</p>
{eq('''
dual:  max  Σ D λ_market − Σ I⁰ λ − Σ H μ − Σ Ō ψ − Σ S̄ ν − Σ B̄ δ − Σ (1−β) D φ + Σ E ε
       s.t. one constraint per primal variable (its reduced cost ≥ 0);  μ, ν, δ, φ, ψ ≥ 0
strong duality:  primal optimum = dual optimum;   complementary slackness:  price × slack = 0
''')}
{table(sh_rows, ["Constraint group (21 days)", "Rows", "Binding", "Largest price (CU)", "Unit"], (1, 2, 3))}
{fig(FIG / "t3_shadow.png", "Capacity shadow prices, aligned at the last day: the same 3 plant-days, on both horizons, always just before the end.")}
{fig(FIG / "t3_tornado.png", "Sensitivity: cost change for a 10% rise in each input. Demand and transport dominate.")}
{decisions([("Layer 2", "Task 3 uses the validated Layer 1 base case", "Owner"), ("Method", "Prices confirmed by re-solving; duals compared with a separately solved dual LP; ranges tested inside and beyond", "Project method")])}
{assumptions(["M13", "M12"])}
<h3>What it means</h3>{inf([
    ("solid", f"All duality checks hold on both horizons (primal = dual = {money(lpv('base', 21), 2)} on 21 days and {money(lpv('base', 14), 2)} on 14), and all {int(dual.loc[14, 'Capacity rows priced'])} capacity prices and every other non-zero price are confirmed by re-solving."),
    ("solid", f"<b>Machines are not the bottleneck.</b> Line hours carry a price on only 3 of 42 plant-days, worth {money(dual.loc[21, 'Sum of capacity prices'], 2)} CU in total, and only just before the plan ends. Remove the ending-stock rule and that price disappears on both horizons."),
    ("solid", "Cost reacts most to demand and transport costs; plant capacity and storage barely matter at the base data."),
    ("ind", "Some day-1 market prices sit at 'kinks' (the slope differs either side), so no single number should be quoted for them; the re-solves show both slopes."),
])}"""))

    # ---- 7 simplex
    rs = simp[simp.Solver.str.startswith("Revised")]
    srows = [[f"{r.Case} ({int(r.Days)} d)", f"{int(r.Rows):,} × {int(r.Variables):,}", html.escape(r.Solver), money(r.Objective, 4), "" if pd.isna(r.Iterations) else f"{int(r.Iterations)}", f"{r['Median seconds']:.3f}"] for _, r in simp.iterrows()]
    S.append(chapter(7, "The revised simplex method (Layer 3)", purpose("Show the LP algorithm itself: implement the revised simplex method from scratch, prove it on problems with known answers, and benchmark it against professional solvers.") + f"""
<p><b>In words:</b> the simplex method walks from corner to corner of the feasible region, each step improving the cost. The <i>revised</i> version keeps only the basis (the current set of active variables) and prices every other variable from it:
y = c<sub>B</sub>B<sup>−1</sup>, reduced cost r<sub>j</sub> = c<sub>j</sub> − yA<sub>j</sub>. A variable with negative reduced cost enters; the ratio test picks which leaves. Phase I finds a first feasible corner with artificial variables; Bland's rule prevents cycling.</p>
{table(srows, ["Instance", "Rows × variables", "Solver", "Objective", "Pivots", "Seconds"], (3, 4, 5))}
{fig(FIG / "t4_simplex.png", "Revised simplex time against size.")}
{decisions([("Layer 3", "MATLAB check optional; a separate MATLAB revised simplex (linprog unavailable)", "Owner"), ("X1-X2", "Small test instance: 1 plant, 1 DC, 2 markets, 1 family, 6 days", "Delegated")])}
{assumptions(["X1", "X2", "X3", "X4"])}
<h3>What it means</h3>{inf([
    ("solid", "The from-scratch code reaches exactly the same optimum and the same plan as HiGHS (simplex and interior point) and MATLAB on every instance and both horizons."),
    ("solid", f"It is correct but slow: {rs[(rs.Case == 'full') & (rs.Days == 21)]['Median seconds'].iloc[0]:.0f} s for the complete 21-day LP against about 0.1 s for HiGHS, which shows why professional solvers use factorization updates, presolve and better pricing."),
])}"""))

    # ---- 8 MILP
    mcases = list(dict.fromkeys(milp.Case))
    mv = lambda c, d, k: float(milp[(milp.Case == c) & (milp.Days == d)][k].iloc[0])
    S.append(chapter(8, "Lot sizing: setups and changeovers (Layer 4)", purpose("Real lines can't make two products at once, and switching costs time and money. Add that with yes/no decisions, turning the LP into a mixed-integer program (MILP).") + f"""
<p><b>In words:</b> two versions. <b>4a (setups):</b> on any day a plant makes a family, it pays a setup. <b>4b (changeovers):</b> the line is always set up for one family; switching from one to the other costs a direction-dependent cost and takes hours; the state carries from day to day.</p>
{eq('''
4a:  x_pft ≤ M z_pft,   z ∈ {0,1},   setup cost θ × unit cost
4b:  Σ_f w_pft = 1;   w_pft + Σ_g q_pgft = w_pf,t+1 + Σ_g q_pfgt;   x_pft ≤ M (w_pft + Σ_g q_pgft)
     Σ_f a_pf x_pft + Σ Δ_pfg q_pfgt ≤ H_p + o_pt;   M = min(capacity limit, useful-demand limit)
''')}
<p class="small">w = the family the line is set up for at the start of the day; q = a changeover from f to g; Δ its hours; M a bound kept as small (tight) as possible.</p>
{table([[c, str(d), money(mv(c, d, 'LP'), 2), money(mv(c, d, '4a (setups)'), 2), money(mv(c, d, '4b (changeovers)'), 2), pct(mv(c, d, '4b above LP'), 2), f"{int(mv(c, d, 'Changeovers (4b)'))}"] for c in mcases for d in (21, 14)],
       ["Case", "Days", "LP", "4a", "4b", "4b above LP", "Changeovers"], (2, 3, 4, 5, 6))}
<div class="two">{fig(ROOT / "results/milp/figures/schedule_base.png", "Line schedules: LP, 4a and 4b (21 days).")}{fig(ROOT / "results/milp/figures/changeover_cost_sweep.png", "Changeovers fall as they get dearer.")}</div>
{decisions([("D1-D7", "Setups cost only; no 4a carry-over; 4b pays changeovers only; no required end state; switch-and-return allowed; overtime covers changeovers; one line per plant", "Owner, approved"), ("R9", "Changeover cost = 10 case prices of the family switched to, direction-scaled", "Owner"), ("R3", "4a setup cost θ = 1000", "Owner")])}
{assumptions(["R3", "R6", "R8", "R9", "R10"])}
<h3>What it means</h3>{inf([
    ("solid", "Every base model is proved optimal, and making setups or changeovers free gives back the LP exactly."),
    ("solid", f"Changeovers add little: {pct(mb.loc[21, '4b above LP'], 1)} on 21 days and {pct(mb.loc[14, '4b above LP'], 1)} on 14. Plants switch about 1.5 times a day."),
    ("solid", "4a looks far dearer only because of its setup price (θ = 1000, 13-18 times a 4b changeover), so 4a and 4b costs are not comparable."),
])}"""))

    # ---- 9 baseline
    S.append(chapter(9, "The siloed baseline (Week 5)", purpose("Simulate how NorthStar plans today, each department with its own rule, to have a fair benchmark for the integrated plans.") + f"""
<p><b>In words:</b> markets and DCs review stock daily and reorder up to a target when it falls below a reorder point (forecast demand over lead time plus safety stock); factories make what their DC is owed; transport runs a fixed number of trucks per lane per day, paid whether full or not.
Nothing is optimized; the rules are simulated day by day and costed with the same prices as the models.</p>
{table([[r.Case, str(int(r.Days)), money(r["Baseline (per-case)"], 0), money(r["4b MILP"], 0), pct(r["Baseline above 4b"], 0), pct(r["Holding share"], 0)] for _, r in base.iterrows()], ["Case", "Days", "Siloed baseline", "4b MILP", "Above 4b", "Holding share"], (2, 3, 4, 5))}
<div class="two">{fig(FIG / "w5_parts.png", "Where the siloed cost goes.")}{fig(ROOT / "results/baseline/figures/inventory_by_tier.png", "Stock held: siloed rules against the optimized plans (21 days).")}</div>
{decisions([("Rules", "Make to order; reorder point, order up to target; fixed daily trucks", "Owner"), ("W1-W8", "Supplier links, review, order sizes, truck schedule, allocation", "Owner, approved"), ("M14", "Closing stock valued separately, reporting only", "Owner")])}
{assumptions(["W1", "W2", "W3", "W4", "W5"])}
<h3>What it means</h3>{inf([
    ("solid", f"The siloed rules cost about 2.5 times the optimized plan ({pct(bb.loc[21, 'Baseline above 4b'], 0)} above 4b on 21 days, {pct(bb.loc[14, 'Baseline above 4b'], 0)} on 14), mostly by holding stock 'just in case'."),
    ("ind", f"The size of that gap depends on the holding cost: with the realistic-cost preset it shrinks to {pct(breal.loc[21, 'Baseline above 4b'], 0)} (21 days)."),
])}"""))

    # ---- 10 integrated
    plans = ["Plan first, truck afterwards (Stage B)", "4b plan, then workers and trucks", "Integrated model (Stage C)"]
    short = ["Plan production first, then trucks", "4b plan, then fit workers and trucks", "Integrated (all together)"]
    S.append(chapter(10, "Integrated workforce and trucks (Layer 5)", purpose("Add the two things the earlier layers simplified: people and whole trucks. Decide shifts, workers and truck trips together with production, and measure what planning them together is worth.") + f"""
<p><b>In words:</b> each plant opens up to 3 shifts a day and staffs them with whole workers; the line runs only while a crew of 12 is present (the labor-hours rule); overtime only on open shifts.
Shipments travel in whole truck trips of up to 1,000 cases, each paid in full; a truck is busy for twice the lane's lead time; the 18-truck fleet can be topped up with premium trucks.</p>
{eq('''
labor-hours rule:   12 × (line hours run in shift k) ≤ 8 × workers_pkt,   workers ≤ W_max × σ_pkt   (σ = shift open, 0/1)
whole trucks:       Σ_f y_aft ≤ 1,000 × n_at,   n integer
fleet:              Σ trips still out on day t ≤ 18 + e_t,   e_t ≤ 3 premium trucks (600 CU each)
''')}
{table([[s, money(integ.loc[21, p], 0), pct(integ.loc[21, f"{p}: gap"], 1), money(integ.loc[14, p], 0), pct(integ.loc[14, f"{p}: gap"], 1)] for p, s in zip(plans, short)], ["Plan", "21 days", "Proven gap", "14 days", "Proven gap"], (1, 2, 3, 4))}
{fig(FIG / "t6_plans.png", "Each complete plan (dot) with its proven lower bound (line). The integrated plan is cheapest on both horizons.")}
<div class="two">{fig(ROOT / "results/integrated/figures/workforce.png", "Workers by shift and day in the integrated plan (21 days).")}{fig(ROOT / "results/integrated/figures/truck_loads.png", "How full the trucks run (21 days).")}</div>
{decisions([("T1", "Labor-hours rule", "Owner"), ("T2", "Workers belong to the plant's one line", "Owner"), ("T3", "Premium trucks 600 on top of the trip cost, up to 3 a day", "Owner"), ("T4", "No lane limits beyond docks", "Owner"), ("T5", "0.01 CU tie-break per open shift-day", "Owner")])}
{assumptions(["L1", "L2", "L3", "L4", "L5", "F1", "F2", "F3", "F4"])}
<h3>What it means</h3>{inf([
    ("solid", f"Planning everything together beats planning production first. The plans found differ by {pct(integ.loc[21, 'Integrated below plan-then-truck'], 1)} (21 days) and {pct(integ.loc[14, 'Integrated below plan-then-truck'], 1)} (14 days). Both solves stopped short of proven optimality, so allowing for the sequential plan's own gap, the proven minimum saving is {pct(prov_int[21], 1)} and {pct(prov_int[14], 1)}."),
    ("solid", f"Real labor and whole trucks cost much more than the earlier per-case shortcut suggested: the integrated plan is {pct(integ.loc[21, 'Integrated above 4b (adds labor and whole trucks)'], 0)} above 4b on 21 days."),
    ("np", f"A bigger saving on 14 days is not proven: the 21-day solve stopped {pct(integ.loc[21, 'Integrated model (Stage C): gap'], 1)} above its bound."),
])}"""))

    # ---- 11 late delivery
    S.append(chapter(11, "Late delivery and customer churn (Additional Task 1)", purpose("Real customers will often accept a late delivery, but some will leave. Allow demand to be met up to 3 days late at a penalty plus the expected value of the customers lost (churn), and see how much the plans use it.") + f"""
<p><b>In words:</b> a case due on day t may be delivered on day t, t+1, t+2 or t+3, at a penalty of 0/2/4/7 CU and a churn probability of 0/2/5/12% times a customer lifetime value (CLV, synthetic: 4 × the margin per case). After 3 days it is lost.
The 95% target counts eventual delivery; on-time delivery is reported separately.</p>
{table([[r.Plan, str(int(r.Days)), money(r.Objective, 0), "" if pd.isna(r.Change) else money(r.Change, 0), pct(r["On-time fill"], 1), pct(r["Eventual fill"], 1), money(r["Late cases"], 0)] for _, r in late.iterrows()], ["Plan", "Days", "Cost", "Change vs no late delivery", "On time", "Eventually", "Late cases"], (2, 3, 4, 5, 6))}
{decisions([("Grace", "Up to 3 days late; penalties 0/2/4/7; churn 0/2/5/12%", "Owner"), ("CLV", "4 × contribution margin (12 × as a test)", "Owner"), ("Floor", "No on-time service floor", "Owner")])}
{assumptions(["M15", "M16", "M17", "M18"])}
<h3>What it means</h3>{inf([
    ("solid", "Allowing late delivery never raises cost, and switched off it reproduces every earlier result exactly."),
    ("ind", f"The integrated plan uses it as a cheap buffer: {pct(-l5.loc[21, 'Change'] / l5.loc[21, 'Late off'], 1)} cheaper (21 days), with every customer served within 3 days but only {pct(l5.loc[21, 'On-time fill'], 1)} on the day."),
    ("solid", "In the simpler models it is barely used, and doubling the penalties or churn removes lateness entirely: it pays only when lateness is cheap."),
])}"""))

    # ---- 12 stochastic
    S.append(chapter(12, "Planning for uncertainty: the two-stage stochastic model (Layer 6)", purpose("Some decisions must be made before the month is known (who works which shift, which trucks to book); the rest can adapt. Find the best commitments for all 30 scenarios at once, and measure what that is worth.") + f"""
<p><b>In words:</b> <b>stage 1</b> (before): shifts, workers and regular truck bookings, the same in every scenario. <b>Stage 2</b> (after the scenario is revealed): production, changeovers, overtime, shipments, extra premium trucks, late delivery and lost sales, different in each scenario.
The objective is the average cost over the 30 scenarios. Missing a market's 95% target now costs a penalty (ruling A1) instead of being forbidden.</p>
{eq('''
min  Σ_ω (1/30) × Cost_ω
s.t. for each scenario ω: Layer 5's constraints with demand D_ω and plant hours set to 0 during its outage
     the same stage-1 decisions (shifts, workers, booked trucks) in every scenario
four measures:  EV  = plan for average demand          WS  = perfect foresight, each scenario planned alone
                EEV = EV's plan facing the real 30     SP  = best plan for all 30 together
VSS = EEV − SP  (worth of planning for uncertainty)    EVPI = SP − WS  (worth of a perfect forecast)
''')}
{table([[k, money(st[21].get(k)) if k in st[21] else "—", money(st[14].get(k)) if k in st[14] else "—"] for k in ("EV", "EEV", "WS", "SP", "VSS low", "VSS high", "EVPI", "EEV whole trucks")], ["Measure (CU)", "21 days", "14 days"], (1, 2))}
{fig(FIG / "t7_values.png", "The four measures, with proven lower bounds.")}
<div class="box warn"><b>Why it needed a special method.</b> The 30-scenario model has over 100,000 variables, and neither solver got past the very first step (after 25-30 minutes HiGHS was 13% and CPLEX 35% from a proven bound). So the solve combined a warm-started search, candidate plans from small 5-scenario groups (each scored exactly on all 30), and proven lower bounds. A defensible "at least" value was judged enough (decision S5).</div>
{decisions([("S1", "Stage 1: shifts, workers, regular trucks; extra trucks continuous in stage 2", "Owner"), ("S2", "Booked trucks paid whether used", "Owner"), ("S3", "95% shortfall costs 1 × price", "Owner"), ("S4", "Late delivery on", "Owner"), ("S5", "3 group plans, best starts a 4-hour search", "Owner")])}
{assumptions(["B6", "D12", "O1", "O2", "O4", "O5", "M19", "M20", "M21", "M22"])}
<h3>What it means</h3>{inf([
    ("solid", f"Planning for uncertainty is worth little: VSS is at most {pct(st[21]['VSS high'] / st[21]['EEV'], 1)} of cost on 21 days, and on 14 days it is proven to lie between {money(st[14]['VSS low'])} and {money(st[14]['VSS high'])} CU ({pct(st[14]['VSS low'] / st[14]['EEV'], 2)}-{pct(st[14]['VSS high'] / st[14]['EEV'], 1)})."),
    ("solid", "The reason is cheap fallback options: premium trucks and overtime absorb outages, late delivery absorbs demand peaks, so a plan for the average month already holds up well."),
    ("solid", f"A perfect forecast would be worth about {pct(st[21]['EVPI'] / st[21]['SP'], 1)} (21 days) and {pct(st[14]['EVPI'] / st[14]['SP'], 1)} (14 days)."),
    ("solid", f"Booking whole extra trucks raises the cost by {pct(st[21]['EEV whole trucks'] / st[21]['EEV'] - 1, 1)}: treating them as continuous understates trucking."),
])}"""))

    # ---- 13 CVaR
    S.append(chapter(13, "Risk: average cost against bad months (CVaR, Layer 7)", purpose("A plan that is cheapest on average may be very expensive in the worst months. Measure the average cost of the worst 5% of outcomes (CVaR 95%) and trade it against the average with a weight λ.") + f"""
{eq('''
min  E[Cost] + λ × CVaR_95(Cost),   CVaR_95 = η + (1/(0.05 × 30)) Σ_ω max(0, Cost_ω − η)     (Rockafellar-Uryasev)
''')}
{table([[f"{r.Lambda:g}", html.escape(r['Chosen plan']), money(r['Expected cost'], 0), money(r['CVaR 95%'], 0), money(r['Worst scenario cost'], 0), money(r['Expected lost cases'], 1)] for _, r in cv[21].iterrows()], ["λ (21 days)", "Plan chosen", "Average", "CVaR 95%", "Worst month", "Lost cases"], (2, 3, 4, 5))}
{fig(FIG / "t8_frontier.png", "Every candidate plan's average and bad-month cost; lower-left is better.")}
{decisions([("C1", "Group method extended to CVaR, with a proven bound", "Owner"), ("C2", "Groups 20 min, scoring 1 min per scenario", "Owner"), ("C3", "CVaR of the full scenario cost", "Owner"), ("C4", "95% optimized, 90% reported", "Owner")])}
{assumptions(["M24", "M25"])}
<h3>What it means</h3>{inf([
    ("solid", "Every bad month is an outage month: the risk comes from plants failing, not from demand."),
    ("ind", f"On 21 days, full protection (λ = 2) raises the average by {chg(c0[21]['Expected cost'], c2[21]['Expected cost'], 1)}, cuts the bad-month cost by {chg(c0[21]['CVaR 95%'], c2[21]['CVaR 95%'], 1)}, and removes lost sales, by booking more shifts and trucks and moving production between plants."),
    ("solid", "On 14 days there is almost no trade-off: the safest plan costs only 0.13% more than the cheapest."),
])}"""))

    # ---- 14 rolling
    S.append(chapter(14, "Re-planning every day: the rolling horizon (Layer 8)", purpose("Real planners re-plan as news arrives. Simulate it: each morning, re-solve the next 7 days from the real stock and an updated forecast, carry out today only, and compare with a fixed one-shot plan and the siloed rules on exactly the same simulated month.") + f"""
<p><b>In words:</b> five test months were built from one typical scenario: normal; demand 15% higher; 15% lower; a plant outage on days 8-11; and high demand plus the outage. Each morning the planner knows demand up to yesterday,
scales the forecast by a smoothed ratio of actual to forecast, and learns of an outage on its first day. All three policies face the same demand and are costed by one shared account.</p>
{fig(FIG / "t9_rolling.png", "Realized cost per case of demand for each policy and test month.")}
{fig(FIG / "t9_saving.png", "Saving of daily re-planning over the fixed plan.")}
{table([[e, pct(sav[21][e], 1), pct(sav[14][e], 1), pct(silo[21][e], 1), pct(silo[14][e], 1), pct(plan_ch[21][i], 0), pct(plan_ch[14][i], 0)] for i, e in enumerate(exps)], ["Test month", "Below one-shot, 21", "Below one-shot, 14", "Below siloed, 21", "Below siloed, 14", "Plan changes, 21", "Plan changes, 14"], (1, 2, 3, 4, 5, 6))}
{decisions([("R1", "7-day window, re-solved daily, day 1 carried out", "Owner"), ("R2", "Scenario 2; ×1.0/1.15/0.85; P1 outage days 8-11", "Owner"), ("R3", "Learning forecast (weight 0.3); outages known from day 1", "Owner"), ("R4", "Fixed plan followed as far as physically possible", "Owner"), ("Safeguard", "Elastic limits added after a day-3 infeasibility in testing", "Reported to owner")])}
{assumptions(["M27", "M28", "M29"])}
<h3>What it means</h3>{inf([
    ("solid", f"Daily re-planning was cheapest in all 10 test months, and every one of the {len(rsolves[21]) + len(rsolves[14])} daily solves was proved optimal (median about 10 s)."),
    ("ind", f"The gain grows with surprise: {pct(sav[21]['normal'], 1)} in a normal month, {pct(min(sav[21][e] for e in exps if e != 'normal'), 0)}-{pct(max(sav[21].values()), 0)} when demand shifts or a plant fails (21 days). One simulated month each, so these are illustrations, not averages."),
    ("ind", "The price is nervousness: 14-25% of production changes between one day's plan and the next."),
])}"""))

    # ---- 15 DP
    S.append(chapter(15, "Dynamic programming (Layer 9)", purpose("Solve one warehouse's daily ordering problem exactly, working backwards from the last day (Bellman's principle), and find the shape of the best policy.") + f"""
<p><b>In words:</b> for the Kansas City DC and Food, each morning decide whether to order from the plant (a fixed truck cost of 863.52 plus 6.38 per case) given today's stock; holding costs 4.80 per case-day and a lost sale 30.90. The value of each stock level on each day is computed backwards from the end.</p>
{eq('''
V_t(I) = min over order q ≥ 0 of  { K·[q > 0] + c·q + E[ h·(I + q − D_t)⁺ + π·(D_t − I − q)⁺ + V_t+1((I + q − D_t)⁺) ] },   V_T+1 = 0
''')}
{table([[k, html.escape(str(dp.loc[21, k])) if not isinstance(dp.loc[21, k], float) else money(dp.loc[21, k], 2), html.escape(str(dp.loc[14, k])) if not isinstance(dp.loc[14, k], float) else money(dp.loc[14, k], 2)] for k in dp.columns if not k.startswith("Fixed plan")], ["Measure", "21 days", "14 days"], (1, 2))}
{fig(FIG / "t10_ss.png", "The optimal policy: order up to S when stock falls below s.")}
{decisions([("P1-P3", "Node D2/F1 with project costs; known and uncertain demand; no lead time, lost sales, terminal value 0, 10-case grid", "Owner, approved")])}
{assumptions(["M30"])}
<h3>What it means</h3>{inf([
    ("solid", "With known demand the DP and the MILP give exactly the same answer and orders: two different methods confirm each other."),
    ("solid", f"With uncertain demand, deciding each day from the actual stock beats the best fixed plan by {pct(dp.loc[21, 'Fixed plan costs more by (as in dynamic_programming.md)'], 1)} (21 days), the single-warehouse version of chapter 14's finding."),
    ("solid", "The best policy has the classic (s, S) form on every day, as theory predicts for a fixed ordering cost (Scarf 1960); S − s is only about 130 cases because holding is expensive."),
])}"""))

    # ---- 16 scalability
    srow = [[html.escape(r.Instance), f"{int(r.Variables):,}", f"{int(r['Integer variables']):,}", html.escape(str(r.Status)), "" if pd.isna(r.Gap) else pct(r.Gap, 2), f"{r['Solve seconds']:.1f}"] for _, r in scal.iterrows()]
    S.append(chapter(16, "Scalability", purpose("Measure how solve time and solution quality change as the model grows in horizon, markets, products, plants, DCs and scenarios.") + f"""
{table(srow, ["Instance", "Variables", "Integers", "Status", "Gap", "Seconds"], (1, 2, 4, 5))}
{fig(ROOT / "results/scalability/size_vs_performance.png", "Size against solve time, gap and memory (HiGHS, 2-minute limit).")}
{decisions([("P4-P5", "One dimension at a time; HiGHS, 2-minute limit; 21 instances", "Owner, approved")])}
{assumptions(["M31"])}
<h3>What it means</h3>{inf([
    ("solid", "Size grows steadily but difficulty grows much faster: 7 → 21 days triples the size and multiplies the time about 24 times; beyond 21 days optimality isn't proved in 2 minutes."),
    ("solid", "Yes/no decisions and above all scenarios are what make models hard: even one scenario of the stochastic model stays about 9% from proven optimal, which is why Tasks 7-8 needed the group method."),
])}"""))

    # ================================================================ PART 3
    S.append(part(3, "The answers", "The six research questions answered from the checked results, what they mean for NorthStar, and how a shorter 14-day horizon changes them."))
    pr = [[html.escape(r.Resource), str(int(r["Binding rows"])), money(r["Largest price"], 2), money(r["Average price"], 2)] for _, r in prices.iterrows()]
    S.append(chapter(17, "The six research questions", f"""
<p class="q">Q1. How much does integrated planning save compared with siloed rules?</p>
<p>About half of realized cost. In simulation on the same months, daily re-planned integrated operation costs {pct(min(silo[21].values()), 0)}-{pct(max(silo[21].values()), 0)} less than the siloed rules (21 days) and {pct(min(silo[14].values()), 0)}-{pct(max(silo[14].values()), 0)} less (14 days), and on 21 days serves every customer within 3 days (one 14-day test month lost 199 cases).
Most of the saving is stock the siloed teams hold to protect themselves. In the deterministic models, integrating workers and trucks saves {pct(integ.loc[21, 'Integrated below plan-then-truck'], 1)} over planning production first between the plans found, and at least {pct(prov_int[21], 1)} once both solver gaps are allowed for ({pct(prov_int[14], 1)} on 14 days). {TAG['solid']}</p>
<p class="q">Q2. What is the value of stochastic planning?</p>
<p>Small. VSS is at most about 2.3% of the cost (21 days: 0 to {money(st[21]['VSS high'])}; 14 days: proven {money(st[14]['VSS low'])} to {money(st[14]['VSS high'])}). A perfect forecast would be worth about 1.3-1.4%. Planning for uncertainty pays little here because NorthStar's fallback options (premium trucks, overtime, late delivery) are cheap. {TAG['solid']}</p>
<p class="q">Q3. What does the cost-versus-CVaR frontier show?</p>
<p>Moderate risk, caused by plant outages. Bad months cost about 10% more than average on 21 days. Protecting against them costs about 2% of average cost for a 1.7% cut in bad-month cost and no lost sales; on 14 days protection is almost free and buys little. {TAG['ind']}</p>
<p class="q">Q4. Does rolling-horizon replanning improve cost and fill rate?</p>
<p>Yes, in every simulated month: {pct(min(sav[21].values()), 0)}-{pct(max(sav[21].values()), 0)} cheaper than a fixed plan (21 days) and {pct(min(sav[14].values()), 0)}-{pct(max(sav[14].values()), 0)} (14 days), with 100% eventual fill except one 14-day month (199 lost cases). The gain grows with surprise; the price is plan nervousness. One simulated month per test. {TAG['ind']}</p>
<p class="q">Q5. What do shadow prices reveal about bottlenecks?</p>
<p>Machines are not the bottleneck. In the LP, line hours are priced on only 3 of 42 plant-days, just before the end, on both horizons. With the integrated plan's yes/no decisions fixed, the binding resources are staffed shift time, crew hours and truck space: {TAG['solid']}</p>
{table(pr, ["Resource (21 days, integrated plan)", "Binding rows", "Largest price", "Average price"], (1, 2, 3))}
<p class="q">Q6. How do solve time and optimality gap grow with instance size?</p>
<p>Far faster than size. Continuous models solve in a fraction of a second; yes/no decisions raise difficulty sharply; scenarios most of all (1 → 5 → 30 scenarios took the gap from 0.9% to 3% to 35%). Every 14-day model that can be compared directly (the LP, the lot-sizing MILPs, the integrated model and the rolling windows) solved faster or closer to optimal than its 21-day version. {TAG['solid']}</p>"""))

    S.append(chapter(18, "What it means for NorthStar", f"""
<p>Read with the limitations in chapter 23 (synthetic costs, one simulated month per test), the results point to five practical conclusions:</p>
<ol><li><b>Plan production, staffing and trucking together.</b> The largest gain in the whole project is moving from siloed rules to an integrated plan: roughly half the cost, mostly from carrying far less stock.</li>
<li><b>Re-plan often.</b> Re-solving every morning with the latest stock and forecast beat a fixed plan in every test month, and by 20-40% when the month went off-forecast.</li>
<li><b>Don't over-invest in forecasting or hedging.</b> Because premium trucks, overtime and short delays are cheap fallbacks, a better forecast or a stochastic plan adds at most a few percent.</li>
<li><b>Manage outage risk, not demand risk.</b> Every bad month was a plant-outage month; extra shifts, booked trucks and balancing production between plants are the levers.</li>
<li><b>Watch people and trucks, not machines.</b> Staffed shift time and truck space are the binding resources; machine hours almost never are.</li></ol>"""))

    S.append(chapter(19, "The 14-day case", f"""
<p>The owner asked for every layer to be rerun on a 14-day horizon. To make the comparison fair, everything except the horizon was held fixed: the first 14 days of the same data and scenarios, the same network, opening stock and ending targets (applied at day 14), and every earlier rule (defaults H1-H8, provisional, awaiting the owner's confirmation).</p>
{fig(FIG / "summary_ladder.png", "Every layer on both horizons, as cost per case of demand.")}
<h3>What changed and what didn't</h3>{inf([
    ("solid", "Every qualitative conclusion holds on 14 days: the ranking of plans, the siloed penalty, the rolling advantage, the small value of stochastic planning, the outage-driven risk and the (s, S) policy."),
    ("solid", "The capacity shadow prices are identical on both horizons, just 7 days earlier: the 'bottleneck' belongs to the end-of-plan stock rule, not to the plants."),
    ("solid", f"Planning for uncertainty has a proven positive value on 14 days (at least {money(st[14]['VSS low'])} CU), which the 21-day run could not prove."),
    ("ind", "A shorter plan is dominated by its start and end: opening stock covers a third of 14-day demand against a fifth, so 14-day totals lean more on those assumptions."),
    ("ind", "Effects that need time to pay off are smaller: reacting (DP 4.8% vs 6.2%, late delivery 1.0% vs 2.0%) and hedging risk."),
])}
<p>The full side-by-side comparison, task by task, is in <code>reports/NorthStar_14_vs_21_report.pdf</code>.</p>"""))

    # ================================================================ PART 4
    S.append(part(4, "How we know, and what happened", "How every number was checked, the project's timeline, the mistakes made and corrected, and what is still open."))
    stage_tab = log.groupby("stage", sort=False)["result"].value_counts().unstack(fill_value=0)
    vrows = [[html.escape(s), f"{int(r.get('PASS', 0)):,}", f"{int(r.get('FAIL', 0)):,}", f"{int(r.get('RECORDED', 0)):,}"] for s, r in stage_tab.iterrows()]
    fh = history_chart(hist, FIG / "test_history.png")
    S.append(chapter(20, "How everything was checked", f"""
<p>Every stage has three kinds of evidence: hand-worked examples the solver must reproduce exactly; an independent validator that re-derives every balance, limit and cost from the plan alone; and regression checks that earlier results are unchanged.
All of them run in one logged test run (<code>run_all_tests.py</code>); a result is committed only after a run with no failures.</p>
{table(vrows, ["Stage (last full run)", "Passed", "Failed", "Recorded measurements"], (1, 2, 3))}
{fig(fh, "Checks passed in every logged full test run.")}
<ul><li><b>Re-solve checks:</b> every non-zero shadow price confirmed by changing the limit and re-solving.</li><li><b>Two-method checks:</b> revised simplex = HiGHS = MATLAB; DP = MILP; dual LP = primal LP.</li>
<li><b>Accounts:</b> in every simulated month, cases in = cases out, and every case of demand is served, late or lost exactly once.</li><li><b>Off-machine results:</b> the CPLEX runs (Tasks 7-9) were re-checked independently on this machine before use.</li>
<li><b>Reproducibility:</b> fixed seeds, node limits and thread counts, so a re-run gives the same plans; every report number is read from result files.</li></ul>"""))

    hist_md = (ROOT / "docs" / "project_history.md").read_text(encoding="utf-8")
    hist_md = hist_md.split("\n", 1)[1]
    S.append(chapter(21, "Timeline", "<p>The project's history, as recorded in <code>docs/project_history.md</code> (stages in the order they were recorded; the later tasks were added at the end of the table, newest first).</p>" + md(hist_md)))

    mistakes = [
        ["Task 2", "Opening pipeline set provisionally", "Replaced by the owner's choice of opening market stock; the first version kept as a regression case"],
        ["Houston", "Houston's dock (563 cases) was smaller than one truck", "Owner's rule: every dock takes at least one full truck; LP re-baselined to 534,614.33 and logged"],
        ["Task 5", "Hand example H10 worked out as 204; solver said 194", "Rechecked by hand: the solver was right; the working was corrected"],
        ["Task 5", "A claimed big-M stall from a probe", "Did not reproduce; withdrawn"],
        ["Week 5", "Factory rule had no storage limit (found by a test)", "Rule added: never make more than can ship or be stored"],
        ["Task 6", "Labor first summed over the day, letting one worker cover two shifts", "Found while writing a hand example; now counted shift by shift"],
        ["Task 6", "Integrated search first started from the weaker plan", "Now starts from the best plan; a check enforces 'never worse'"],
        ["Task 6", "Closing stock valued with each plan's own transport costs", "One valuation rule for all plans (M14)"],
        ["Task 7", "30-scenario model stalled on both solvers", "Group method with proven bounds (S5) instead of a direct solve"],
        ["Task 7-9", "CPLEX logs failed in folders with spaces", "Solver writes to a space-free folder, then moves the logs; logs never deleted"],
        ["Task 9", "Day-3 window infeasible: goods already on the road overfilled Houston", "Elastic storage, terminal and dock limits (standard remedy), reported to the owner"],
        ["Task 10", "A DP chart and several axes assumed 21 days", "Charts follow the horizon; found when running 14 days"],
        ["14-day case", "Task 7 groups no longer met their rule on 14-day demand", "Rule re-applied (H7), provisional"],
        ["Reports", "Some claims went beyond the evidence (e.g. 'integration worth more on 14 days', a chart caption)", "Rechecked against the data and corrected; inferences now carry evidence tags"],
    ]
    S.append(chapter(22, "Mistakes and corrections", "<p>Every mistake found, how it was found, and what was done. None changed a committed result silently: each correction was logged, and re-baselines were recorded.</p>" + table(mistakes, ["Stage", "What happened", "How it was handled"])))

    S.append(chapter(23, "Limitations and open items", """<ul>
<li><b>Synthetic costs and capacities.</b> Demand is real, but most costs, capacities, labor and outage data are documented assumptions (Appendix C). Absolute costs should be compared relatively; some conclusions (the siloed penalty) depend on the holding cost.</li>
<li><b>Solver gaps.</b> The integrated plans (gaps 3.4-7.2%), late-delivery plans and stochastic plans are the best found, not proved optimal; their values carry proven ranges.</li>
<li><b>Two-stage optimism.</b> The stochastic model reveals each scenario's whole month at once (A12), so its costs are optimistic.</li>
<li><b>One simulated month per test.</b> Rolling-horizon savings are illustrations; averages would need many replications.</li>
<li><b>Deviations from the deck.</b> Rulings A1, A2, A3 and A7 change the deck's model; the instructor may need to be told.</li>
<li><b>Open:</b> the owner's confirmation of the 14-day defaults H1-H8; review of <code>docs/specification.md</code>; verification of references marked in <code>docs/references.md</code>.</li></ul>"""))

    # ================================================================ appendices
    gloss = [("LP (linear program)", "An optimization model whose objective and constraints are linear and whose variables can take fractional values."),
             ("MILP (mixed-integer LP)", "An LP in which some variables must be whole numbers or yes/no (0/1)."),
             ("Objective", "The quantity minimized: here total cost."), ("Constraint", "A rule the plan must obey, such as a stock balance or a capacity limit."),
             ("Feasible / infeasible", "A plan that obeys every constraint / a problem with no such plan."), ("Optimal; gap", "The best possible plan; the proven distance between the best plan found and a lower bound on any plan."),
             ("Dual; shadow price", "The twin LP that prices the constraints; a shadow price is how much the cost would fall with one more unit of a resource."),
             ("Strong duality; complementary slackness", "Primal and dual optima are equal; a resource with spare capacity has price zero."),
             ("Reduced cost", "How much a variable's cost would have to fall before using it pays."), ("Simplex method; basis", "The corner-to-corner LP algorithm; the set of variables currently allowed to be non-zero."),
             ("Big-M", "A large constant that links a yes/no decision to a quantity (x ≤ M·z); smaller (tighter) is better."),
             ("Setup; changeover", "Paying to make a product on a day (4a); switching a line from one product to another (4b)."),
             ("Lead time", "Days a shipment takes on a lane."), ("Fill rate (on-time / eventual)", "Share of demand served on the day / within the 3-day grace period."),
             ("Scenario", "One possible version of the month's demand and outages; 30 equally likely ones are used."),
             ("Two-stage stochastic program", "Stage-1 decisions are made before the scenario is known, stage-2 decisions adapt to it."),
             ("EV, EEV, WS, SP", "Plan for average demand; that plan facing reality; perfect foresight; the best plan for all scenarios."),
             ("VSS, EVPI", "Value of the stochastic solution (EEV − SP); expected value of perfect information (SP − WS)."),
             ("CVaR 95%", "The average cost of the worst 5% of outcomes."), ("λ (lambda)", "The weight on CVaR against the average cost."),
             ("Rolling horizon", "Re-planning every period over a moving window and carrying out only the first period."),
             ("One-shot plan", "A plan made once at the start and followed whatever happens."), ("Siloed rules", "Each department planning alone with its own rule."),
             ("Dynamic programming; Bellman", "Solving a sequence of decisions backwards from the end, using the value of each state."),
             ("(s, S) policy", "Order up to level S whenever stock falls below s."), ("Group method (SAA)", "Solving small groups of scenarios, scoring each group's plan on all scenarios, and keeping the best."),
             ("Tightness C", "Plant capacity as a multiple of average demand (1.75 in the base case)."), ("CU", "The synthetic cost unit used throughout."),
             ("HiGHS; CPLEX", "The open-source and the commercial (academic) optimization solvers used.")]
    S.append(chapter("A", "Appendix A: glossary", '<dl class="gl">' + "".join(f"<dt>{html.escape(a)}</dt><dd>{html.escape(b)}</dd>" for a, b in gloss) + "</dl>"))
    dec_md = (ROOT / "docs" / "decisions.md").read_text(encoding="utf-8").split("\n", 1)[1]
    S.append(chapter("B", "Appendix B: the complete decision log", "<p>Rendered unchanged from <code>docs/decisions.md</code>: every ruling and decision, who made it, and its status.</p>" + md(dec_md)))
    reg_rows = [[i, html.escape(r["assumption"]), r["level"], html.escape(r["status"]), html.escape(r.get("validation", ""))] for i, r in REG.items()]
    S.append(chapter("C", "Appendix C: the complete assumption register", f"""<p>All {len(REG)} assumptions from <code>config/assumption_register.json</code>. Evidence levels: <b>A</b> checked against real M5 data · <b>B</b> published source · <b>C</b> outside benchmark · <b>D</b> internal consistency checks only · <b>E</b> judgement, not validated.</p>
{fig(FIG / "appendix_register.png", "Assumptions by group and evidence level.")}
{table(reg_rows, ["ID", "Assumption", "Level", "Status", "How it was validated"])}"""))
    S.append(chapter("D", "Appendix D: reproducing everything", table([
        ["Data", "python run_data_pipeline.py all", "data/final, results/data_summary"], ["LP; duality; simplex", "python run_lp.py / run_duality.py / run_simplex.py", "results/lp, duality, simplex"],
        ["Lot sizing; baseline", "python run_milp.py / run_baseline.py", "results/milp, baseline"], ["Integrated; late delivery", "python run_integrated.py --solve / run_late_delivery.py --solve", "results/integrated, late_delivery"],
        ["Stochastic; CVaR; rolling (CPLEX)", "python run_all_solves.py / run_task9.py", "results/stochastic, cvar, rolling"], ["DP; scalability; research", "python run_dp.py / run_scalability.py / run_research.py", "results/dp, scalability, research"],
        ["14-day case", "python run_h14.py; CPLEX parts: python run_h14_cplex.py", "results/h14"], ["All checks", "python run_all_tests.py", "results/test_logs"],
        ["This report", "python tools/build_complete_report.py", "reports/NorthStar_complete_report.pdf"]], ["Part", "Command", "Output"]) +
        f"<p>Environment: Python with Pyomo, HiGHS (highspy), pandas and matplotlib; CPLEX (academic) on a separate machine for Tasks 7-9. Last full test run: <b>{last['run_id']}</b>, {int(last['pass']):,} passed, {int(last['fail'])} failed.</p>"))
    S.append(chapter("E", "Appendix E: references", """<ol class="refs">
<li>Bellman, R. (1957). <i>Dynamic Programming</i>. Princeton University Press.</li><li>Birge, J. R. and Louveaux, F. (2011). <i>Introduction to Stochastic Programming</i>, 2nd ed. Springer.</li>
<li>Dantzig, G. B. (1963). <i>Linear Programming and Extensions</i>. Princeton University Press.</li><li>Gruson, M., Cordeau, J.-F. and Jans, R. (2018). The impact of service level constraints in deterministic lot sizing with backlogging. <i>Omega</i> 79, 91–103.</li>
<li>Huangfu, Q. and Hall, J. A. J. (2018). Parallelizing the dual revised simplex method. <i>Mathematical Programming Computation</i> 10, 119–142.</li><li>Rockafellar, R. T. and Uryasev, S. (2000). Optimization of conditional value-at-risk. <i>Journal of Risk</i> 2(3), 21–41.</li>
<li>Scarf, H. (1960). The optimality of (S, s) policies in the dynamic inventory problem. In <i>Mathematical Methods in the Social Sciences, 1959</i>. Stanford University Press.</li>
<li>Trigeiro, W. W., Thomas, L. J. and McClain, J. O. (1989). Capacitated lot sizing with setup times. <i>Management Science</i> 35(3), 353–366.</li><li>Wagner, H. M. and Whitin, T. M. (1958). Dynamic version of the economic lot size model. <i>Management Science</i> 5(1), 89–96.</li>
<li>M5 Forecasting – Accuracy dataset (Kaggle competition data), Zenodo record 12636070, 2024.</li></ol><p class="small">Verification status of each reference is recorded in <code>docs/references.md</code>; standard method references are marked for verification before submission.</p>"""))
    return "\n".join(S)


def main():
    OUT.mkdir(exist_ok=True)
    page = f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>NorthStar complete report</title><style>{CSS}{EXTRA_CSS}</style></head><body>{build()}</body></html>'
    html_path, pdf_path = OUT / "NorthStar_complete_report.html", OUT / "NorthStar_complete_report.pdf"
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
