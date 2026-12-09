"""The six NorthStar research questions, answered from the results of every task. See docs/research_conclusions.md.

    python run_research.py

Q1 integration vs siloed rules     Week 5 baseline, Task 6, Task 9 (same realized demand)
Q2 value of stochastic planning     Task 7 (VSS, EVPI)
Q3 cost-versus-CVaR frontier        Task 8
Q4 rolling-horizon replanning       Task 9
Q5 shadow prices                    Task 3 (LP) and, computed here, the integrated model with its whole-number
                                    decisions fixed at Task 6's plan and re-solved as an LP (the deck's method)
Q6 solve time and gap vs size       every layer's solver records, the stochastic probes, Task 9's horizon sweep
Writes results/research/*.csv. Questions whose results aren't available yet are marked as pending.
"""
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402
import pyomo.environ as pyo  # noqa: E402
from pyomo.contrib.appsi.solvers.highs import Highs  # noqa: E402

from northstar.data import generate  # noqa: E402
from northstar.integrated import data as int_data  # noqa: E402
from northstar.integrated import model as int_model  # noqa: E402
from northstar.integrated import results as int_results  # noqa: E402
from northstar.lp import data as lp_data  # noqa: E402
from northstar.milp import data as milp_data  # noqa: E402

R = ROOT / "results"
OUT = R / "research"


def read(path):
    p = R / path
    return pd.read_csv(p) if p.exists() else None


def integrated_prices(config):
    """Fix Task 6's whole-number decisions, re-solve Layer 5 as an LP, and read its shadow prices (Q5)."""
    path = R / "integrated" / "plans" / "integrated.json"
    if not path.exists():
        return None, None
    inst = lp_data.load_instance(ROOT, config, options=replace(lp_data.base_options(config), trip_cost_share=False))
    setup = milp_data.load_setup_data(ROOT, config)
    res = int_data.load_resources(ROOT, config, inst)
    sol, _ = int_results.load_plan(path)
    m = int_model.build_integrated(inst, setup, res, shift_tiebreak=config["integrated"]["shift_tiebreak"])
    fixed = {"line_state": sol.milp.state, "changeover": sol.milp.moves, "shift_open": sol.shifts, "workers": sol.workers, "trips": sol.trips, "extra_trucks": sol.extra}
    for name, values in fixed.items():
        var = getattr(m, name)
        for k in var:
            var[k].domain = pyo.Reals  # a fixed integer still makes the solver treat the model as a MIP, with no duals
            var[k].fix(round(values.get(k, 0.0)))
    opt = Highs()
    opt.highs_options = {"solver": "simplex", "output_flag": False}
    opt.config.load_solution = False
    result = opt.solve(m)
    if str(result.termination_condition).rsplit(".", 1)[-1] != "optimal":
        return None, str(result.termination_condition)
    result.solution_loader.load_vars()
    duals = result.solution_loader.get_duals()
    groups = {"capacity": "Line hours (CU per hour)", "split_time": "Shift time split (CU per hour)", "labor_hours": "Crew hours (CU per line hour)",
              "staffed_time": "Open-shift hours (CU per hour)", "fleet_limit": "Fleet (CU per truck-day)", "truck_capacity": "Truck space (CU per case)",
              "dock_limit": "Dock (CU per case)", "storage_limit": "Storage (CU per case)", "ending_stock": "Ending stock (CU per case)", "fill_rate": "95% target (CU per case)"}
    rows = []
    for con, value in duals.items():
        comp = con.parent_component().local_name
        if comp in groups and abs(value) > 1e-6:
            rows.append({"Resource": groups[comp], "Constraint": con.name, "Shadow price": abs(value)})
    detail = pd.DataFrame(rows, columns=["Resource", "Constraint", "Shadow price"])
    summary = detail.groupby("Resource")["Shadow price"].agg(["count", "max", "mean"]).reset_index().rename(columns={"count": "Binding rows", "max": "Largest price", "mean": "Average price"}) if len(detail) else detail
    return detail, summary


def main():
    config = generate.load_config(ROOT)
    OUT.mkdir(parents=True, exist_ok=True)
    answers = []

    # Q1: integration vs siloed rules.
    bl = read("baseline/summary_table.csv") if (R / "baseline/summary_table.csv").exists() else None
    roll = read("rolling/run1/summary.csv") if (R / "rolling/run1/summary.csv").exists() else read("rolling/summary.csv")
    if roll is not None:
        for exp in dict.fromkeys(roll["Experiment"]):
            part = roll[roll["Experiment"] == exp].set_index("Policy")
            if {"Siloed rules", "Rolling horizon", "One-shot"} <= set(part.index):
                s, r, o = (float(part.loc[p, "Total realized cost"]) for p in ("Siloed rules", "Rolling horizon", "One-shot"))
                answers.append({"Question": "Q1 integration vs siloed", "Case": exp, "Measure": "Saving of rolling integrated plan over siloed rules", "Value": s - r, "Share": (s - r) / s})
                answers.append({"Question": "Q1 integration vs siloed", "Case": exp, "Measure": "Saving of one-shot integrated plan over siloed rules", "Value": s - o, "Share": (s - o) / s})
    else:
        answers.append({"Question": "Q1 integration vs siloed", "Case": "pending", "Measure": "Task 9 simulation results needed", "Value": None, "Share": None})

    # Q2: value of stochastic planning.
    v = read("stochastic/run1_no_groups/values.csv")
    if v is not None:
        d = dict(v.itertuples(index=False, name=None))
        for k in ("EEV", "SP", "WS", "VSS high", "EVPI", "EVPI high", "EEV whole trucks"):
            answers.append({"Question": "Q2 value of stochastic planning", "Case": "Task 7 run 1", "Measure": k, "Value": d.get(k), "Share": None})
    # Q3: frontier.
    cv = read("cvar/run1/cvar_results.csv")
    if cv is not None:
        for r in cv.to_dict("records"):
            answers.append({"Question": "Q3 cost vs CVaR", "Case": f"lambda {r['Lambda']:g}", "Measure": "Average cost / CVaR95", "Value": r["Expected cost"], "Share": r["CVaR 95%"]})
    # Q4: rolling horizon.
    if roll is not None:
        for exp in dict.fromkeys(roll["Experiment"]):
            part = roll[roll["Experiment"] == exp].set_index("Policy")
            if {"Rolling horizon", "One-shot"} <= set(part.index):
                rc, oc = float(part.loc["Rolling horizon", "Total realized cost"]), float(part.loc["One-shot", "Total realized cost"])
                rf, of = float(part.loc["Rolling horizon", "Fill rate (eventual)"]), float(part.loc["One-shot", "Fill rate (eventual)"])
                answers.append({"Question": "Q4 rolling horizon", "Case": exp, "Measure": "Cost: one-shot minus rolling (positive = rolling cheaper)", "Value": oc - rc, "Share": (oc - rc) / oc})
                answers.append({"Question": "Q4 rolling horizon", "Case": exp, "Measure": "Fill rate: rolling minus one-shot (percentage points)", "Value": (rf - of) * 100, "Share": None})
    else:
        answers.append({"Question": "Q4 rolling horizon", "Case": "pending", "Measure": "Task 9 simulation results needed", "Value": None, "Share": None})

    # Q5: shadow prices.
    detail, summary = integrated_prices(config)
    if detail is not None:
        detail.to_csv(OUT / "integrated_shadow_prices.csv", index=False, lineterminator="\n")
        summary.to_csv(OUT / "integrated_shadow_price_summary.csv", index=False, lineterminator="\n")
        for r in summary.to_dict("records"):
            answers.append({"Question": "Q5 shadow prices", "Case": "integrated model, Task 6 plan fixed", "Measure": r["Resource"], "Value": r["Largest price"], "Share": r["Binding rows"]})
        print(summary.to_string(index=False), flush=True)

    # Q6: solve time and gap vs size.
    rows = []
    perf = read("integrated/solver_performance.csv")
    if perf is not None:
        for r in perf.to_dict("records"):
            rows.append({"Model": f"Layer 5: {r['Plan']}", "Engine": "HiGHS", "Variables": None, "Seconds": r.get("Seconds"), "Gap": r.get("Gap")})
    probe = read("stochastic/probe.csv")
    if probe is not None:
        for r in probe.to_dict("records"):
            rows.append({"Model": f"Stochastic: {r['problem']}", "Engine": r["engine"], "Variables": r["variables"], "Seconds": r["solve_seconds"], "Gap": r["gap"]})
    sc = read("rolling/run1/scalability.csv") if (R / "rolling/run1/scalability.csv").exists() else read("rolling/scalability.csv")
    if sc is not None:
        for r in sc.to_dict("records"):
            rows.append({"Model": f"Layer 5, {r['Horizon (days)']}-day horizon", "Engine": r["Engine"], "Variables": r["Variables"], "Seconds": r["Seconds"], "Gap": r["Gap"]})
    pd.DataFrame(rows).to_csv(OUT / "scalability_all.csv", index=False, lineterminator="\n")
    for r in rows:
        answers.append({"Question": "Q6 solve time and gap", "Case": r["Model"], "Measure": f"seconds ({r['Engine']})", "Value": r["Seconds"], "Share": r["Gap"]})

    pd.DataFrame(answers).to_csv(OUT / "research_answers.csv", index=False, lineterminator="\n")
    print(f"Wrote {len(answers)} rows to results/research/research_answers.csv", flush=True)


if __name__ == "__main__":
    main()
