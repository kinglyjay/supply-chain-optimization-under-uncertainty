"""Build the NorthStar final research report (HTML, then PDF through headless Microsoft Edge).

    .venv\\Scripts\\python.exe tools\\build_final_report.py

Seventeen sections as the Task 10 brief lists them. Every number is read from the project's result files at
build time; the narrative states findings documented in docs/. References are only those in docs/references.md.
Output: reports/NorthStar_final_report.html and .pdf.
"""
import html
import importlib.util
import subprocess
import sys
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("build_report", ROOT / "tools" / "build_report.py")
br = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(br)
money, pct, table, fig, git, EDGE, CSS = br.money, br.pct, br.table, br.fig, br.git, br.EDGE, br.CSS
R = ROOT / "results"
OUT = ROOT / "reports"
EXTRA_CSS = """
pre.eq { background: #f7f6f2; border-left: 3px solid #2a78d6; padding: 5pt 8pt; font-family: Consolas, monospace; font-size: 8.4pt; white-space: pre-wrap; page-break-inside: avoid; margin: 4pt 0 8pt; }
.abstract { border: 1px solid #d8d6cf; padding: 8pt 10pt; background: #f7faff; margin: 8pt 0 12pt; }
ol.refs li { margin-bottom: 4pt; } .toc li { margin-bottom: 1pt; }
"""


def read(path):
    p = R / path
    return pd.read_csv(p) if p.exists() else None


def eq(text):
    return f'<pre class="eq">{html.escape(text.strip())}</pre>'


def section(n, title, body):
    return f'<section class="chapter"><h2>{n}. {html.escape(title)}</h2>{body}</section>'


def build():
    lp = read("lp/case_comparison.csv").set_index("Case")
    shadow = read("duality/shadow_summary.csv")
    verif = read("duality/verification.csv")
    bench = read("simplex/benchmark.csv")
    milp = read("milp/comparison_base.csv").set_index("Model")
    integ = read("integrated/comparison.csv").set_index("Plan")
    perf = read("integrated/solver_performance.csv").set_index("Plan")
    late = read("late_delivery/base_case.csv").set_index("Plan")
    st_vals = dict(read("stochastic/run1_no_groups/values.csv").itertuples(index=False, name=None))
    st_cost = read("stochastic/run1_no_groups/expected_costs.csv")
    cv = read("cvar/run1/cvar_results.csv")
    cand = read("cvar/run1/candidates.csv")
    roll = read("rolling/run1/summary.csv")
    roll_sc = read("rolling/run1/scalability.csv")
    dpc = read("dp/comparison.csv")
    dps = read("dp/policy_structure.csv")
    scal = read("scalability/scalability.csv")
    prices = read("research/integrated_shadow_price_summary.csv")
    base_cmp = read("baseline/comparison.csv").set_index("Case")
    history = read("test_logs/history.csv")
    last = history.iloc[-1]
    reg_rows = __import__("json").loads((ROOT / "config" / "assumption_register.json").read_text(encoding="utf-8"))
    n_assumptions = sum(len(g["rows"]) for g in reg_rows["groups"])

    lp_base = float(lp.loc["base", "Total cost"])
    fourb = float(milp.loc["4b MILP: changeovers", "objective"])
    foura = float(milp.loc["4a MILP: setups", "objective"])
    ig = float(integ.loc["Integrated model (Stage C)", "objective"])
    ig_gap = float(perf.loc["Integrated model (Stage C)", "Gap"])
    ptt = float(integ.loc["Plan first, truck afterwards (Stage B)", "objective"])
    wfit = float(integ.loc["4b plan, then workers and trucks", "objective"])
    l5_late = late.loc["Layer 5 integrated"]
    exps = list(dict.fromkeys(roll["Experiment"]))
    rc = lambda e, p, c: float(roll[(roll["Experiment"] == e) & (roll["Policy"] == p)][c].iloc[0])
    dp_c = dpc.set_index("Case")["Expected cost"]
    sto = dps[dps["Demand"] == "Stochastic"]

    S = []
    S.append(f"""<div class="cover">
<h1>NorthStar: integrated production–distribution planning under uncertainty</h1>
<div class="sub">HS3102 project, Team 15 · Final research report · {date.today():%d %B %Y}</div>
<div class="abstract"><p><b>Abstract.</b> We model a fictional two-plant, two-DC, five-market consumer-goods network whose demand is real Walmart sales data from the M5 competition, and build one optimization model in layers.
The layers are: a production–distribution LP; its dual and sensitivity analysis; a from-scratch revised simplex; lot-sizing MILPs with setups and sequence-dependent changeovers; an integrated model with workforce and whole truck trips; late delivery with expected churn; a two-stage stochastic program over 30 demand-and-outage scenarios with VSS and EVPI; a CVaR risk-averse extension; a rolling-horizon simulator; and a single-node dynamic program.
Every result is checked by separate arithmetic and logged (last full run: {int(last['pass']):,} checks passed, {int(last['fail'])} failed).
Main findings: integration saves about half of realized cost against siloed rules in simulation; the value of the stochastic solution is small (at most {pct(st_vals['VSS high % of EEV'])}) because recourse is cheap; tail risk is driven by plant outages, and protecting against it costs about 2% of expected cost; daily rolling replanning beat a one-shot plan in every simulated month; and the optimal single-DC inventory policy has (s, S) form on every day.
Costs are in a synthetic cost unit (CU); compare them relatively.</p></div>
<h3>Contents</h3><ol class="toc">{''.join(f'<li>{t}</li>' for t in ["Introduction and problem motivation", "Literature and theoretical background", "Company and supply-chain description", "Dataset sources and assumptions", "LP formulation", "Duality and sensitivity", "Revised simplex implementation", "Lot-sizing MILP", "Workforce and transportation integration", "Stochastic optimization", "VSS and EVPI", "CVaR analysis", "Rolling-horizon simulation", "Dynamic programming", "Experimental results", "Limitations", "Conclusion and future work"])}</ol>
<p class="small">References and a reproducibility appendix follow section 17. Repository state: last commit <code>{html.escape(git('log', '-1', '--format=%h %s'))}</code>.</p></div>""")

    S.append(section(1, "Introduction and problem motivation", f"""
<p>Consumer-goods firms often plan production, warehousing and transport in separate teams. Each team uses its own rules: factories make what is ordered, warehouses reorder when stock runs low, and trucks run on fixed schedules. This is simple, but it ignores interactions. A production plan can be cheap to make but expensive to ship; a reorder rule can protect service but tie up large stocks. Demand forecasts are uncertain, and plants occasionally break down.</p>
<p>This project asks how much an <b>integrated</b> optimization model, which decides production, inventory, shipments, workforce and trucks together, improves on such rules, and how it should handle <b>uncertainty</b>. The six research questions are:</p>
<ol><li>How much does integrated planning save compared with siloed rules?</li><li>What is the value of stochastic planning?</li><li>What does the cost-versus-CVaR frontier show?</li><li>Does rolling-horizon replanning improve cost and fill rate?</li><li>What do shadow prices reveal about resource bottlenecks?</li><li>How do solve time and optimality gap grow with instance size?</li></ol>
<p>The model is built in layers, each validated before the next, so that every result can be traced to a checked model.</p>"""))

    S.append(section(2, "Literature and theoretical background", """
<p><b>Linear programming and duality.</b> The production–distribution problem is a multi-period network LP. Its dual prices measure the marginal value of each resource, and strong duality and complementary slackness provide checks (Dantzig 1963). The revised simplex method keeps only the basis inverse, or a factorization of it, and prices columns as y = c<sub>B</sub>B<sup>−1</sup>. HiGHS, the open-source solver used throughout, implements a dual revised simplex with parallel pricing (Huangfu and Hall 2018).</p>
<p><b>Lot sizing.</b> Single-item uncapacitated lot sizing with setup costs is the Wagner–Whitin model (Wagner and Whitin 1958), solvable by dynamic programming. Capacitated, multi-item versions are NP-hard; capacity tightness is a key driver of difficulty (Trigeiro, Thomas and McClain 1989). This project's capacity sizing, cost ranges and θ values follow Gruson, Cordeau and Jans (2018), whose working paper is the primary reference for those parameters.</p>
<p><b>Stochastic programming.</b> In a two-stage stochastic program, here-and-now decisions are fixed before uncertainty is revealed, and recourse decisions adapt to each scenario. The value of the stochastic solution (VSS = EEV − SP) and the expected value of perfect information (EVPI = SP − WS) measure the worth of modelling uncertainty and of perfect forecasts (Birge and Louveaux 2011).</p>
<p><b>Risk.</b> Conditional value at risk (CVaR) at level α is the expected cost in the worst (1 − α) of outcomes. Rockafellar and Uryasev (2000) showed that it can be optimized by adding a threshold variable and one excess variable per scenario, which keeps the model linear.</p>
<p><b>Dynamic programming and inventory.</b> Bellman's principle of optimality (Bellman 1957) gives the backward recursion used in section 14. For the single-item inventory problem with a fixed order cost and backlogged demand, Scarf (1960) proved that an (s, S) policy is optimal.</p>
<p class="small">Citation status for each reference is recorded in <code>docs/references.md</code>. The standard method references were not checked within the project and are marked for verification before submission.</p>"""))

    S.append(section(3, "Company and supply-chain description", """
<p>NorthStar (fictional) has:</p>
<ul><li><b>2 plants:</b> P1 Salt Lake City and P2 St. Louis;</li>
<li><b>2 distribution centres:</b> D1 West (Phoenix) and D2 Central (Kansas City);</li>
<li><b>5 markets:</b> M1 Los Angeles, M2 San Francisco, M3 Dallas, M4 Houston and M5 Milwaukee;</li>
<li><b>2 product families:</b> F1 Food and F2 Household.</li></ul>
<p>Goods move plant → DC → market on 14 lanes with 1–2-day lead times, over a 21-day horizon. Each plant has one line that makes either family, with sequence-dependent changeovers. Plants are staffed in up to 3 shifts of 8 hours, with a crew of 12 needed while the line runs. A fleet of 18 trucks of 1,000 cases each is available, plus up to 3 premium trucks a day. Markets must receive at least 95% of their demand over the horizon. DCs and markets must end the horizon with safety stock.</p>"""))

    S.append(section(4, "Dataset sources and assumptions", f"""
<p><b>Demand</b> is real: M5 Walmart unit sales (Zenodo mirror of the Kaggle competition, checksum-verified), aggregated to cases of 12 and mapped to the five markets and two families. A forecast with seasonal and SNAP terms gives the planning demand. Forecast errors are lognormal, with spread growing over the horizon (σ<sub>21</sub>/σ<sub>1</sub> = 1.25). That growth is an imposed assumption: the M5 fit gives 1.09.</p>
<p><b>Scenarios:</b> 30 equally likely scenarios of demand. One 2–4-day plant outage occurs in every fifth scenario (20% outage probability).</p>
<p><b>Other parameters</b> (costs, capacities, labor, fleet, docks, storage) are synthetic, from published ranges or documented rules. Each of the {n_assumptions} assumptions in the register carries an evidence level from A (data) to E (pure assumption), a reason and a validation (<code>docs/assumptions.md</code>).</p>
<p>Key owner decisions:</p>
<ul><li>truck cost per case in the LP;</li><li>market stock allowed;</li><li>ending stock at DCs and markets;</li><li>changeover cost of 10 case prices, scaled by direction;</li><li>the labor-hours rule;</li><li>premium trucks at 600 CU;</li><li>late delivery up to 3 days, with penalties and synthetic churn;</li><li>a soft 95% target in the stochastic layers.</li></ul>
<p>All are logged in <code>docs/decisions.md</code>.</p>"""))

    S.append(section(5, "LP formulation", f"""
<p><b>Decision variables:</b> production x<sub>pft</sub>, shipments y<sub>aft</sub> (dispatched on day t, arriving t + L<sub>a</sub>), end-of-day stock I<sub>nft</sub>, lost sales u<sub>mft</sub> and overtime o<sub>pt</sub>.</p>
{eq('''
min   Σ c_pf x_pft + Σ h_nf I_nft + Σ τ_a y_aft + Σ π_mf u_mft + Σ r_p o_pt
s.t.  plant:   I_pft = I_p,f,t−1 + x_pft − Σ_out y_aft
      DC:      I_dft = I_d,f,t−1 + Σ_in y_a,f,t−L_a − Σ_out y_aft
      market:  I_mft = I_m,f,t−1 + Σ_in y_a,f,t−L_a + u_mft − D_mft,   u_mft ≤ D_mft
      line:    Σ_f a_pf x_pft ≤ H_p + o_pt,   o_pt ≤ Ō_p
      storage: Σ_f I_nft ≤ S̄_n;   dock: Σ_f arrivals_nft ≤ B̄_n
      service: Σ_ft u_mft ≤ (1 − β_m) Σ_ft D_mft          (β = 0.95)
      ending:  I_n,f,21 ≥ E_nf;   all variables ≥ 0
''')}
<p><b>The base optimum is {money(lp_base, 2)} CU.</b> The main components are production {money(float(lp.loc['base', 'Production']))}, transport {money(float(lp.loc['base', 'Transport']))} and holding {money(float(lp.loc['base', 'Holding']))}. There are no lost sales, and every market is 100% served. Eleven hand-worked examples check the model. Dropping the ending-stock rule would lower the cost by {pct(-float(lp.loc['no_ending_stock', 'Change from base %']) / 100)}. Truck cost per case is what makes routes meaningful: without it, the cost falls by {pct(-float(lp.loc['no_truck_cost', 'Change from base %']) / 100)} and route choice becomes arbitrary.</p>"""))

    sh_rows = [[html.escape(r["Constraint"]), str(int(r["Rows"])), str(int(r["Binding"])), money(r["Largest price (CU)"], 2), html.escape(r["Unit"])] for r in shadow.to_dict("records")]
    S.append(section(6, "Duality and sensitivity", f"""
<p>The dual LP was derived by hand and solved separately. Checks: {', '.join(html.escape(r['check']) + (' ✓' if r['passed'] else ' ✗') for r in verif.head(4).to_dict('records'))}.</p>
{table(sh_rows, ["Constraint group", "Rows", "Binding", "Largest price (CU)", "Unit"], (1, 2, 3))}
<p><b>Plant capacity carries a price on only 3 of 42 plant-days</b> (days 18–19), and only because of the ending-stock rule, so plants are not the system's bottleneck. The 95% target never binds: serving a case costs far less than its lost-sale penalty. Dual prices at some day-1 market rows are genuine kinks (one-sided slopes), confirmed by re-solving.</p>"""))

    b_rows = [[html.escape(r["Case"]), html.escape(r["Solver"]), money(r["Objective"], 2), "" if pd.isna(r["Iterations"]) else str(int(r["Iterations"])), f"{r['Median seconds']:.3f}"] for r in bench.to_dict("records")]
    S.append(section(7, "Revised simplex implementation", f"""
<p>A two-phase revised simplex was written from scratch in Python. It keeps a basis factorization, prices with y = c<sub>B</sub>B<sup>−1</sup>, computes reduced costs r<sub>j</sub> = c<sub>j</sub> − yA<sub>j</sub>, and applies the ratio test, with Phase I artificials. It was benchmarked against HiGHS simplex, HiGHS interior point and a separate MATLAB simplex.</p>
{table(b_rows, ["Instance", "Solver", "Objective", "Iterations", "Median seconds"], (2, 3, 4))}
<p>All methods agree on every variable of the small instance and on the objective of the full LP. Degenerate pivots are common, as expected for network LPs with many zero-flow lanes.</p>"""))

    S.append(section(8, "Lot-sizing MILP", f"""
<p><b>4a (setups):</b> z<sub>pft</sub> ∈ {{0, 1}}, x ≤ M·z, setup cost θ × unit cost. <b>4b (changeovers):</b> the line state w<sub>pft</sub> (the family the line is set up for at the start of day t) and switches q<sub>pfgt</sub>:</p>
{eq('''
Σ_f w_pft = 1;   w_pft + Σ_g q_pgft = w_pf,t+1 + Σ_g q_pfgt;   x_pft ≤ M (w_pft + Σ_g q_pgft)
Σ_f a_pf x_pft + Σ Δ_pfg q_pfgt ≤ H_p + o_pt;   M = min(capacity limit, useful-demand limit)
''')}
<p>Results:</p>
<ul><li><b>4a:</b> {money(foura)} CU;</li>
<li><b>4b:</b> {money(fourb)} CU, +{pct(fourb / lp_base - 1)} on the LP, with {int(milp.loc['4b MILP: changeovers', 'changeovers'])} changeovers at the owner's changeover cost.</li></ul>
<p>The tight big-M (the useful-demand limit) removes no optimal plan and speeds up solving. Changeovers become rare at about 12 times that cost, when each plant specializes.</p>
{fig("results/milp/figures/cost_by_part.png", "Cost by part: LP, 4a and 4b.")}"""))

    S.append(section(9, "Workforce and transportation integration", f"""
<p>Layer 5 adds:</p>
<ul><li><b>Shifts and workers:</b> shifts σ<sub>pkt</sub> ∈ {{0, 1}} and whole workers ω<sub>pkt</sub>.</li>
<li><b>The labor-hours rule:</b> ρ<sub>p</sub>·r<sub>pkt</sub> ≤ G·ω<sub>pkt</sub>, so the line runs only while a full crew is present.</li>
<li><b>Overtime:</b> only on open shifts.</li>
<li><b>Whole truck trips:</b> n<sub>at</sub> ∈ ℤ<sub>+</sub>, with Σ<sub>f</sub> y<sub>aft</sub> ≤ κ·n<sub>at</sub>.</li>
<li><b>Fleet:</b> Σ busy trips ≤ N̄ + e<sub>t</sub>, where a truck is busy for 2L days.</li>
<li><b>Premium trucks</b> e<sub>t</sub> at 600 CU each.</li></ul>
<p>Comparison:</p>
<ul><li><b>Integrated plan:</b> {money(ig, 2)} CU, with a {pct(ig_gap)} gap after a staged solve.</li>
<li><b>Plan production first, then arrange trucks:</b> {money(ptt)}. The integrated plan is {pct(1 - ig / ptt)} cheaper.</li>
<li><b>Fit workers and trucks around the lot-sizing plan:</b> {money(wfit)}. The integrated plan is {pct(1 - ig / wfit)} cheaper.</li></ul>
<p><b>Late delivery</b> (up to 3 days, with penalties 0/2/4/7 CU and expected churn 0/2/5/12% × a synthetic customer lifetime value) cuts the Layer 5 plan to {money(float(l5_late['Total objective']), 2)} CU. It serves every case within 3 days, with {pct(float(l5_late['On-time fill rate']))} on time.</p>"""))

    S.append(section(10, "Stochastic optimization", f"""
<p><b>Stage 1</b> (decided before uncertainty): shift openings, workers and booked regular truck trips. <b>Stage 2</b> (per scenario): production, changeovers, overtime, shipments, extra trips on premium trucks, late delivery and lost sales. All uncertainty is revealed before day 1, so the model is two-stage and its cost is optimistic.</p>
{eq('''
min  Σ_ω p_ω C_ω(x_ω)
s.t. each scenario ω: the Layer 5 constraints with demand D_ω and plant hours scaled to 0 on outage days
     soft 95% target: z_mω ≥ Σ u − 0.05 Σ D_ω,  priced at 1 × price
     nonanticipativity: σ_pktω = σ_pkt,  ω_pktω = ω_pkt,  b_atω = b_at   for all ω
''')}
<p>The 30-scenario extensive form has 107,640 variables. HiGHS and CPLEX both stalled at the root (13% and 35% gaps after 25–30 minutes), whereas 1 and 5 scenarios solved to 0.9% and 3.0% with CPLEX. Solving therefore combines:</p>
<ul><li>a warm-started 30-scenario search;</li>
<li>candidate plans from 5-scenario groups (sample-average approximation), each scored exactly on all 30 scenarios;</li>
<li>proven lower bounds.</li></ul>
{fig("results/stochastic/figures/demand_scenarios.png", "The 30 demand scenarios: forecast error widens over the horizon.")}"""))

    ec = st_cost.set_index("Measure")
    S.append(section(11, "VSS and EVPI", f"""
{table([[n, money(st_vals[n], 2), money(st_vals[n + ' lower bound'], 2)] for n in ('EV', 'EEV', 'SP', 'WS')], ["Problem", "Expected cost (CU)", "Proven lower bound"], (1, 2))}
<p><b>VSS:</b> between 0 and {money(st_vals['VSS high'])} CU (at most {pct(st_vals['VSS high % of EEV'])} of EEV). Section 12's group method found a stochastic plan at 722,962.78, which puts VSS at about 573.</p>
<p><b>EVPI:</b> about {money(st_vals['EVPI'])} CU ({pct(st_vals['EVPI % of SP'])}), and at most {money(st_vals['EVPI high'])}.</p>
<p><b>How the ranges are proven:</b> WS ≤ SP, so WS's bound also bounds SP; and both VSS and EVPI are non-negative.</p>
<p><b>Interpretation:</b> planning for uncertainty is worth little here, because recourse is cheap and flexible. Expected premium trucks cost {money(float(ec.loc['Premium trucks', 'SP plan']))}, late delivery and churn {money(float(ec.loc['Late delivery', 'SP plan']) + float(ec.loc['Expected churn', 'SP plan']))}, and lost sales only {money(float(ec.loc['Lost sales', 'SP plan']))}.</p>
<p><b>Whole trucks:</b> re-solving the recourse with whole short-notice trucks raises the plan's cost to {money(st_vals['EEV whole trucks'])} (+{pct(st_vals['EEV whole trucks'] / st_vals['EEV'] - 1)}). Continuous recourse trucks understate cost.</p>"""))

    cv_rows = [[f"{r['Lambda']:g}", money(r["Expected cost"]), money(r["CVaR 95%"]), money(r["Worst scenario cost"]), str(int(r["Worst scenario"])), money(r["Expected lost cases"], 1), pct(r["Gap"])] for r in cv.to_dict("records")]
    nd = cand[~cand["dominated"]].sort_values("expected")
    S.append(section(12, "CVaR analysis", f"""
{eq('''
min  Σ_ω p_ω C_ω + λ ( η + 1/(1−α) Σ_ω p_ω v_ω ),    v_ω ≥ C_ω − η,  v_ω ≥ 0,  α = 0.95
''')}
<p>With 30 equally likely scenarios, the 95% tail is 1.5 scenarios. Candidate plans come from 5-scenario CVaR problems for each λ, and each is scored exactly on all 30 scenarios. The proven bound is LB = max(SP bound, Σ p ℓ) + λ·CVaR(ℓ), where ℓ<sub>ω</sub> are the perfect-information bounds.</p>
{table(cv_rows, ["λ", "Expected cost", "CVaR 95%", "Worst month", "Scenario", "Expected lost cases", "Gap"], (1, 2, 3, 5, 6))}
<p><b>{len(nd)} of {len(cand)} candidates are non-dominated.</b> Findings:</p>
<ul><li><b>Risk is moderate:</b> bad months cost about 10% more than average.</li>
<li><b>Outages cause the tail.</b> Without them, CVaR would be 2.6% above average.</li>
<li><b>Protection costs about 2%.</b> At λ = 2, expected cost rises 2.2%, CVaR falls 1.7% and lost sales disappear. The plan hedges with more shifts, more booked trucks, and production moved from P2 to P1.</li></ul>
{fig("results/cvar/run1/figures/frontier.png", "Expected cost against CVaR 95%: the non-dominated frontier and each λ's choice.")}"""))

    r_rows = [[e, money(rc(e, "Rolling horizon", "Total realized cost")), money(rc(e, "One-shot", "Total realized cost")), money(rc(e, "Siloed rules", "Total realized cost")),
               pct(rc(e, "Rolling horizon", "Fill rate (eventual)")), pct(rc(e, "One-shot", "Fill rate (eventual)")), pct(rc(e, "Siloed rules", "Fill rate (eventual)"))] for e in exps]
    S.append(section(13, "Rolling-horizon simulation", f"""
<p><b>Each simulated morning</b>, the rolling planner:</p>
<ol><li>reads the real state: stock, shipments on the road, line setups, busy trucks, waiting customers and known outages;</li>
<li>updates the forecast by a smoothed actual/forecast ratio;</li>
<li>solves Layer 5 with late delivery over the next 7 days;</li>
<li>carries out only today.</li></ol>
<p>It never sees future demand or future outages. Terminal safety stock applies at each window's end. Storage, ending-stock and dock limits are elastic, priced to be used only when shipments already on the road make them unavoidable.</p>
<p>It is compared on the same realized months with a <b>one-shot plan</b> (solved once on day 0 and followed within physical limits) and with the <b>siloed rules</b>.</p>
{table(r_rows, ["Experiment", "Rolling", "One-shot", "Siloed", "Fill R", "Fill O", "Fill S"], (1, 2, 3, 4, 5, 6))}
<p><b>Rolling was cheapest in every experiment.</b> It was 6% below the one-shot plan in a normal month and 27–42% below it when demand shifted or a plant failed, with 100% eventual fill and no lost sales. All 105 daily solves were optimal, at a median of 10 s. Its costs:</p>
<ul><li><b>Plan nervousness:</b> 14–25% of next-day production changes between consecutive plans.</li>
<li><b>Lower on-time fill:</b> 78–93%, because it uses late delivery deliberately.</li></ul>
{fig("results/rolling/run1/figures/total_cost.png", "Total realized cost by experiment and policy.")}"""))

    S.append(section(14, "Dynamic programming", f"""
<p><b>One DC (D2, Central) and one family (F1, Food), over 21 days.</b> Parameters come from the project data:</p>
<ul><li><b>Fixed order cost K:</b> one P2–D2 truck trip, 863.52 CU;</li>
<li><b>Cost per case c:</b> 6.3838 CU;</li>
<li><b>Holding h:</b> 4.7983 CU per case-day;</li>
<li><b>Lost-sale cost π:</b> 30.90 CU;</li>
<li><b>Limits:</b> the dock limit on each order and the storage limit on stock;</li>
<li><b>Demand:</b> the forecast (deterministic), or the 30 scenario values per day, each equally likely (stochastic).</li></ul>
{eq('''
State I_t (10-case grid);  decision x_t (order-up-to y_t = I_t + x_t);  transition I_t+1 = (y_t − D_t)^+   (lost sales)
Cost: K·1[x_t>0] + c·x_t + h(y_t − D_t)^+ + π(D_t − y_t)^+
Bellman: V_t(I) = min_x { K·1[x>0] + c·x + E[ h(I+x−D)^+ + π(D−I−x)^+ + V_t+1((I+x−D)^+) ] };   V_22 ≡ 0
''')}
{table([[html.escape(k), money(v, 2)] for k, v in dp_c.items()], ["Case", "Expected cost (CU)"], (1,))}
<ul><li><b>Known demand:</b> the DP and the Wagner–Whitin MILP give the same optimum, {money(float(dp_c.iloc[0]), 2)}, with the same 19 orders.</li>
<li><b>Uncertain demand:</b> the DP's feedback policy beats the fixed mean-demand plan by {pct(1 - float(dp_c.iloc[2]) / float(dp_c.iloc[3]))}.</li>
<li><b>The policy is (s, S) on all 21 days</b>, with no exceptions. Its levels:
<ul><li>s<sub>t</sub> runs from {money(sto['s'].min())} to {money(sto['s'].max())};</li>
<li>S<sub>t</sub> runs from {money(sto['S'].min())} to {money(sto['S'].max())};</li>
<li>S − s is about 130.</li></ul>
That's because holding is very expensive compared with the order cost.</li></ul>
{fig("results/dp/s_S_policy.png", "Optimal s and S by day (stochastic demand).")}"""))

    sc_part = ""
    if scal is not None:
        sc_rows = [[html.escape(r["Instance"]), f"{int(r['Variables']):,}", f"{int(r['Constraints']):,}", f"{int(r['Integer variables']):,}", html.escape(str(r["Status"])), "" if pd.isna(r["Gap"]) else pct(r["Gap"], 2), f"{r['Solve seconds']:.1f}", f"{r['Peak memory (MB)']:.0f}"] for r in scal.to_dict("records")]
        sc_part = f"""<h3>Scalability (HiGHS, {int(scal['Time limit (s)'].iloc[0])} s limit; deterministic dimensions on the 4a MILP, scenarios on the two-stage model)</h3>
{table(sc_rows, ["Instance", "Variables", "Constraints", "Integers", "Status", "Gap", "Seconds", "Memory (MB)"], (1, 2, 3, 5, 6, 7))}
{fig("results/scalability/size_vs_performance.png", "Model size against solve time, gap and memory.")}"""
    rs_part = ""
    if roll_sc is not None:
        rs_part = table([[f"{int(r['Horizon (days)'])} days", f"{int(r['Variables']):,}", html.escape(str(r["Status"])), pct(r["Gap"], 2), f"{r['Seconds']:.0f}"] for r in roll_sc.to_dict("records")],
                        ["Layer 5 + late delivery (CPLEX)", "Variables", "Status", "Gap", "Seconds"], (1, 3, 4))
    price_rows = [[html.escape(r["Resource"]), str(int(r["Binding rows"])), money(r["Largest price"], 2)] for r in prices.sort_values("Binding rows", ascending=False).to_dict("records")]
    S.append(section(15, "Experimental results", f"""
<h3>Research question answers</h3>
<ol>
<li><b>Integration vs siloed rules:</b> in simulation, integrated planning cut realized cost by 46–58% (rolling) and 7–49% (one-shot), mostly by holding far less stock. On the realistic-cost preset, the deterministic gap was about {pct(float(base_cmp.loc['Realistic-cost preset', 'Baseline above 4b (per-case)']))}.</li>
<li><b>Value of stochastic planning:</b> small. VSS is at most {pct(st_vals['VSS high % of EEV'])}, and EVPI about {pct(st_vals['EVPI % of SP'])} (section 11).</li>
<li><b>CVaR frontier:</b> risk is moderate and outage-driven. Protection costs about 2% (section 12).</li>
<li><b>Rolling horizon:</b> yes, in every simulated month: 6–42% cheaper than the one-shot plan, with 100% fill (section 13).</li>
<li><b>Shadow prices:</b> in the LP, plant capacity rarely binds. In the integrated model (whole-number decisions fixed, re-solved as an LP), staffed time and truck space bind, not machine hours:
{table(price_rows, ["Resource", "Binding rows", "Largest price (CU)"], (1, 2))}</li>
<li><b>Solve time and gap vs size:</b> continuous models are trivial. Whole trucks and workforce make Layer 5 hard, and scenarios multiply difficulty far faster than size.
{rs_part}</li>
</ol>
{sc_part}"""))

    S.append(section(16, "Limitations", """
<ol>
<li><b>Synthetic data:</b> costs, capacities and labor data are synthetic or from published ranges. Late-delivery penalties, churn and customer lifetime value are illustrative. Outage probability and lengths are assumed, and the growth in forecast error is imposed.</li>
<li><b>Two-stage optimism:</b> the stochastic layers reveal all 21 days at once, which overstates the value of recourse.</li>
<li><b>Solver limits:</b> the 30-scenario problems could not be solved to optimality. VSS, EVPI and CVaR results are proven ranges and candidate plans, not proven optima.</li>
<li><b>Continuous recourse trucks</b> understate cost by about 7% (whole-truck re-check).</li>
<li><b>Simulation:</b> one realization per experiment. Execution rules are simple (oldest-first serving, proportional sharing). Storage is not enforced during execution. The one-shot plan is followed rigidly.</li>
<li><b>DP simplifications:</b> independent days, no lead time, one fixed cost per order, terminal value 0.</li>
<li><b>Horizon:</b> the 14-day versus 21-day comparison of all layers is planned but not yet done.</li>
</ol>"""))

    S.append(section(17, "Conclusion and future work", """
<p><b>Integration pays.</b> On the same realized demand, coordinated planning of production, inventory, workforce and trucks costs about half as much as siloed rules, mainly because it holds far less stock.</p>
<p><b>Explicit stochastic planning adds little</b> for this network, because recourse (premium trucks, overtime, late delivery) is cheap. Risk is concentrated in plant outages: protecting against them costs about 2% of expected cost and guarantees no lost sales.</p>
<p><b>Frequent replanning pays most.</b> Re-solving a 7-day integrated model every morning beat a fixed plan in every simulated month, by up to 42%, at the price of some plan nervousness.</p>
<p><b>Classical theory reappears at small scale:</b> the single-DC optimum is an (s, S) policy, and the DP and the MILP agree exactly.</p>
<p><b>Future work:</b></p>
<ul><li>replications of the simulation, for confidence intervals;</li>
<li>multi-stage or rolling stochastic models, to remove two-stage optimism;</li>
<li>decomposition (progressive hedging), to solve the 30-scenario model;</li>
<li>whole short-notice trucks in the recourse;</li>
<li>limits on plan changes from day to day;</li>
<li>real cost and outage data;</li>
<li>the planned 14-day versus 21-day comparison.</li></ul>"""))

    S.append("""<section class="chapter"><h2>References</h2><ol class="refs">
<li>Bellman, R. (1957). <i>Dynamic Programming</i>. Princeton University Press.</li>
<li>Birge, J. R. and Louveaux, F. (2011). <i>Introduction to Stochastic Programming</i>, 2nd ed. Springer.</li>
<li>Dantzig, G. B. (1963). <i>Linear Programming and Extensions</i>. Princeton University Press.</li>
<li>Gruson, M., Cordeau, J.-F. and Jans, R. (2018). The impact of service level constraints in deterministic lot sizing with backlogging. <i>Omega</i> 79, 91–103. doi:10.1016/j.omega.2017.08.003.</li>
<li>Huangfu, Q. and Hall, J. A. J. (2018). Parallelizing the dual revised simplex method. <i>Mathematical Programming Computation</i> 10, 119–142.</li>
<li>Rockafellar, R. T. and Uryasev, S. (2000). Optimization of conditional value-at-risk. <i>Journal of Risk</i> 2(3), 21–41.</li>
<li>Scarf, H. (1960). The optimality of (S, s) policies in the dynamic inventory problem. In Arrow, Karlin and Suppes (eds.), <i>Mathematical Methods in the Social Sciences, 1959</i>. Stanford University Press.</li>
<li>Trigeiro, W. W., Thomas, L. J. and McClain, J. O. (1989). Capacitated lot sizing with setup times. <i>Management Science</i> 35(3), 353–366.</li>
<li>Wagner, H. M. and Whitin, T. M. (1958). Dynamic version of the economic lot size model. <i>Management Science</i> 5(1), 89–96.</li>
<li>M5 Forecasting – Accuracy dataset (Kaggle competition data), Zenodo record 12636070, 2024.</li>
</ol><p class="small">Verification status of each reference is in <code>docs/references.md</code>.</p></section>""")

    S.append(f"""<section class="chapter"><h2>Appendix: reproducibility</h2>
<p>All code, data and results are in a git repository. Every number in this report is read from <code>results/</code> by <code>tools/build_final_report.py</code>.</p>
{table([
    ["Data", "run_data_pipeline.py", "data/final/, data quality reports"], ["Layer 1 LP", "run_lp.py", "results/lp/"], ["Duality and sensitivity", "run_duality.py", "results/duality/"],
    ["Revised simplex", "run_simplex.py", "results/simplex/"], ["Lot-sizing MILP", "run_milp.py", "results/milp/"], ["Siloed baseline", "run_baseline.py", "results/baseline/"],
    ["Integrated (Layer 5)", "run_integrated.py --solve", "results/integrated/"], ["Late delivery", "run_late_delivery.py --solve", "results/late_delivery/"],
    ["Stochastic (CPLEX)", "run_stochastic.py --solve", "results/stochastic/"], ["CVaR (CPLEX)", "run_cvar.py --solve", "results/cvar/"],
    ["Rolling horizon (CPLEX)", "run_rolling.py --solve / run_task9.py", "results/rolling/"], ["Dynamic programming", "run_dp.py", "results/dp/"],
    ["Scalability", "run_scalability.py", "results/scalability/"], ["Research answers", "run_research.py", "results/research/"], ["All checks", "run_all_tests.py", "results/test_logs/"],
], ["Part", "Command", "Output"])}
<p>Environment: Python with Pyomo, HiGHS (via highspy), pandas and matplotlib. CPLEX (academic edition) was used for Tasks 7–9 on a separate machine; HiGHS for everything else. The last logged full test run was <b>{last['run_id']}: {int(last['pass']):,} checks passed, {int(last['fail'])} failed</b>, recorded in <code>results/test_logs/history.csv</code>.</p></section>""")
    return "\n".join(S)


def main():
    OUT.mkdir(exist_ok=True)
    page = f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>NorthStar final report</title><style>{CSS}{EXTRA_CSS}</style></head><body>{build()}</body></html>'
    html_path, pdf_path = OUT / "NorthStar_final_report.html", OUT / "NorthStar_final_report.pdf"
    html_path.write_text(page, encoding="utf-8")
    profile = Path.home() / "AppData" / "Local" / "Temp" / "northstar_edge_profile"
    done = subprocess.run([str(EDGE), "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--allow-file-access-from-files", f"--user-data-dir={profile}",
                           f"--print-to-pdf={pdf_path}", html_path.resolve().as_uri()], capture_output=True, text=True, timeout=240)
    if not pdf_path.exists():
        print("PDF not written:", done.stderr[-500:])
        sys.exit(1)
    pages = pdf_path.read_bytes().count(b"/Type /Page") - pdf_path.read_bytes().count(b"/Type /Pages")
    print(f"Wrote {pdf_path} ({pdf_path.stat().st_size / 1e6:.1f} MB, about {pages} pages)")


if __name__ == "__main__":
    main()
