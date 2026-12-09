"""Run Layer 5 (Task 6) from the project root with the project environment.

    .venv\\Scripts\\python.exe run_integrated.py --solve   solve every plan (about 70 minutes) and save it
    .venv\\Scripts\\python.exe run_integrated.py           re-check the saved plans (seconds); used by run_all_tests

--solve, base case:
    LP and 4b, for reference (their own cost accounting).
    Stage A  workforce block with per-case truck costs (4b's transport view).
    Stage B  Stage A's production and staffing, then real trucks: plan first, truck afterwards.
    Stage C  the integrated model, started from Stage B.
    4b plan  4b's production and changeovers fixed, then workers and trucks chosen around them.
    Trucks   the truck block without workers, started from Stage C, to separate the two blocks.
Every solve stops at a node limit with fixed threads, so a rerun reproduces the plans. Plans that
stop short of the gap target are reported with their proven gap and never called optimal.

Both modes re-check every plan with northstar.integrated.validation, which uses no model equations,
and solve the hand examples. Exit status 1 if anything fails.
--days 14: the 14-day case (H1-H4), results and plans in results/h14/integrated.
"""
import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pyomo.environ as pyo

ROOT = Path(__file__).resolve().parent
DAYS = 21  # planning horizon; set from --days
sys.path.insert(0, str(ROOT / "src"))

from northstar import closing_value  # noqa: E402
from northstar.data import generate  # noqa: E402
from northstar.integrated import data as int_data, examples, model, reporting, results, solve as staged, validation  # noqa: E402
from northstar.lp import data as lp_data, model as lp_model, results as lp_results, solver as lp_solver  # noqa: E402
from northstar.milp import data as milp_data, model as milp_model, reporting as milp_reporting, results as milp_results, solver  # noqa: E402

PLANS = {  # name -> (label, workforce block, truck block, accounting)
    "stage_a_workforce": ("Workforce block, per-case trucks (Stage A)", True, False, "labor; trucks per case"),
    "trucks_only": ("Truck block, no workforce", False, True, "whole trucks; no labor"),
    "fourb_plan_workable": ("4b plan, then workers and trucks", True, True, "labor and whole trucks"),
    "plan_then_truck": ("Plan first, truck afterwards (Stage B)", True, True, "labor and whole trucks"),
    "integrated": ("Integrated model (Stage C)", True, True, "labor and whole trucks"),
}


def csv(frame, path):
    frame.to_csv(path, index=False, lineterminator="\n")


def instances(config):
    inst = lp_data.truncate(lp_data.load_instance(ROOT, config, options=replace(lp_data.base_options(config), trip_cost_share=False)), DAYS)
    share = lp_data.truncate(lp_data.load_instance(ROOT, config), DAYS)
    setup = milp_data.load_setup_data(ROOT, config)
    return inst, share, setup, int_data.load_resources(ROOT, config, inst)


def hand_examples(out):
    rows, ok = [], True
    for ex in examples.all_examples():
        setup = examples.tiny_setup()
        m = model.build_integrated(ex.instance, setup, ex.resources, ex.workforce, ex.trucks)
        report = solver.solve(m, gap=0.0)
        sol = results.extract(m, ex.instance, report, ex.workforce, ex.trucks)
        fails = [c.name for c in validation.validate(ex.instance, setup, ex.resources, sol, ex.workforce, ex.trucks) if not c.passed]
        match = report.is_optimal and abs(report.objective - ex.expected_objective) < 1e-6 and not fails
        ok = ok and match
        rows.append({"Example": ex.name, "Hand answer": ex.expected_objective, "Solver answer": report.objective, "Match": "Yes" if match else "NO", "Working": ex.working})
    table = pd.DataFrame(rows)
    csv(table, out / "hand_examples.csv")
    print(table[["Example", "Hand answer", "Solver answer", "Match"]].to_string(index=False), flush=True)
    return ok


def solve_all(config, out):
    settings = config["integrated"]
    inst, share, setup, res = instances(config)
    plans_dir = out / "plans"
    plans_dir.mkdir(parents=True, exist_ok=True)
    solver_rows = []

    def keep(name, m, report, workforce, trucks):
        sol = results.extract(m, inst if trucks else share, report, workforce, trucks)
        results.save_plan(sol, plans_dir / f"{name}.json", report)
        solver_rows.append({"Plan": PLANS[name][0], "Status": report.status, "Objective": report.objective, "Proven bound": report.bound, "Gap": report.gap, "Nodes": report.nodes, "Seconds": report.seconds})
        print(f"{name:22s} {report.status:14s} obj {report.objective:14,.2f} gap {report.gap if report.gap is not None else float('nan'):.2%} nodes {report.nodes} {report.seconds:7.1f}s", flush=True)
        return sol

    stages = staged.solve_staged(inst, setup, res, settings, inst_with_share=share)
    keep("stage_a_workforce", *stages["A"], True, False)
    b_model, b_report = stages["B"]
    keep("plan_then_truck", b_model, b_report, True, True)

    # 4b's own plan, then workers and trucks fitted around it.
    four_b = milp_model.build(share, setup, milp_model.CHANGEOVER)
    solver.solve(four_b, settings["time_limit_seconds"], 1e-5, threads=settings["threads"], max_nodes=60000)
    fixed = staged.snapshot(four_b)
    m4 = model.build_integrated(inst, setup, res, True, True, shift_tiebreak=settings["shift_tiebreak"])
    report4 = staged.solve_with_fixed(m4, fixed, settings, ("make", "line_state", "changeover"))
    keep("fourb_plan_workable", m4, report4, True, True)

    # Stage C starts from the cheaper of the two complete plans above.
    starts = [("plan_then_truck", b_model, b_report), ("fourb_plan_workable", m4, report4)]
    start_name, start_model, start_report = min((s for s in starts if s[2].has_solution), key=lambda s: s[2].objective)
    c_model, c_report, kept_start = staged.solve_stage_c(inst, setup, res, settings, staged.snapshot(start_model), start_report.objective)
    keep("integrated", c_model, c_report, True, True)
    (out / "stage_c_start.json").write_text(json.dumps({"started_from": start_name, "start_objective": start_report.objective, "start_plan_kept": kept_start}), encoding="utf-8")
    root_bound = solver.relaxation_bound(model.build_integrated(inst, setup, res, True, True, shift_tiebreak=settings["shift_tiebreak"]))
    integrated_values = staged.snapshot(c_model)

    # Trucks without the workforce block, started from the integrated plan.
    m = model.build_integrated(inst, setup, res, False, True)
    staged.restore(m, integrated_values)
    report = staged.solve_with_fixed(m, {}, settings, (), warm=True)
    keep("trucks_only", m, report, False, True)

    csv(pd.DataFrame(solver_rows), out / "solver_performance.csv")
    (out / "root_relaxation.json").write_text(json.dumps({"integrated_root_relaxation": root_bound}), encoding="utf-8")


def check_and_report(config, out):
    inst, share, setup, res = instances(config)
    rows, checks_rows, ok = [], [], True
    lp_m = lp_model.build_model(share)
    lp_report = lp_solver.solve(lp_m)
    lp_sol = milp_results.from_lp(lp_results.extract(lp_m, share, lp_report))
    four_b = milp_model.build(share, setup, milp_model.CHANGEOVER)
    fb_report = solver.solve(four_b, 600, 1e-5, threads=config["integrated"]["threads"], max_nodes=60000)
    fb_sol = milp_results.extract(four_b, share, fb_report, milp_model.CHANGEOVER)
    for label, objective, sol in (("Continuous LP", lp_report.objective, lp_sol), ("4b MILP: changeovers", fb_report.objective, fb_sol)):
        row = {"Plan": label, "Accounting": "no labor; trucks per case", "objective": objective}
        row.update({k: v for k, v in milp_results.metrics(share, setup, sol).items() if k != "objective"})
        rows.append(row)
    loaded = {}
    for name, (label, workforce, trucks, accounting) in PLANS.items():
        sol, solver_info = results.load_plan(out / "plans" / f"{name}.json")
        data_inst = inst if trucks else share
        proved = solver_info and solver_info["status"] == "optimal"
        checks = validation.validate(data_inst, setup, res, sol, workforce, trucks, require_proof=bool(proved))
        if not proved:
            checks = [c for c in checks if c.name != "solver proved optimality"]
        for c in checks:
            checks_rows.append({"plan": label, "group": c.group, "check": c.name, "passed": c.passed, "detail": c.detail})
        ok = ok and all(c.passed for c in checks)
        metrics = results.metrics(data_inst, setup, res, sol)
        # One valuation rule for every plan (M14): the per-case transport costs of the 4b view. With whole
        # trips on, a lane's per-case cost is handling only, which would undervalue the same stock.
        metrics["closing_stock_value"] = closing_value.evaluate(share, sol.milp.base.inventory)["closing_stock_value"]
        metrics["net_cost"] = metrics["objective"] - metrics["closing_stock_value"]
        rows.append({"Plan": label, "Accounting": accounting, **metrics, "solver_status": solver_info["status"], "gap": solver_info["gap"]})
        results.write_tables(data_inst, setup, res, sol, out / name)
        loaded[name] = sol
        print(f"{name:22s} objective {sol.objective:14,.2f}  checks {sum(c.passed for c in checks)}/{len(checks)}", flush=True)
    comparison = pd.DataFrame(rows)
    full = {name: loaded[name].objective for name in ("plan_then_truck", "fourb_plan_workable", "integrated")}
    best_other = min(v for k, v in full.items() if k != "integrated")
    never_worse = full["integrated"] <= best_other + 1e-3
    ok = ok and never_worse
    checks_rows.append({"plan": PLANS["integrated"][0], "group": "Integration", "check": "integrated plan is no worse than any other complete plan", "passed": never_worse,
                        "detail": f"integrated {full['integrated']:,.2f}; best other {best_other:,.2f}"})
    csv(comparison, out / "comparison.csv")
    csv(pd.DataFrame(checks_rows), out / "checks_all.csv")

    # Charts.
    fig = out / "figures"
    fig.mkdir(parents=True, exist_ok=True)
    reporting.cost_figure(comparison.fillna(0), fig / "cost_by_part.png", "Cost by part, base case (accounting differs: see the Accounting column)")
    integ = loaded["integrated"]
    reporting.inventory_figure({"4b MILP": fb_sol.base.inventory, "Plan first, truck afterwards": loaded["plan_then_truck"].milp.base.inventory, "Integrated": integ.milp.base.inventory}, inst, fig / "inventory_by_tier.png")
    reporting.truck_figure(results.truck_table(inst, res, integ), inst, fig / "truck_loads.png")
    reporting.workforce_figure(results.workforce_table(inst, res, integ), res, inst, fig / "workforce.png")
    milp_reporting.schedule_figure({"4b MILP": milp_results.line_schedule(share, setup, fb_sol), "Integrated": milp_results.line_schedule(inst, setup, integ.milp)}, inst, fig / "schedule.png", "Production schedule in line hours: 4b against the integrated plan")
    reporting.write_summary(out, comparison, pd.read_csv(out / "solver_performance.csv"))
    return ok


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--solve", action="store_true", help="solve every plan again (about 70 minutes)")
    parser.add_argument("--days", type=int, default=21, choices=[14, 21])
    args = parser.parse_args()
    global DAYS
    DAYS = args.days
    config = generate.load_config(ROOT)
    out = ROOT / ("results/h14/integrated" if DAYS != 21 else config["integrated"]["results_dir"])
    out.mkdir(parents=True, exist_ok=True)
    if not hand_examples(out):
        print("A hand example failed. Nothing else was run.")
        sys.exit(1)
    if args.solve:
        solve_all(config, out)
    ok = check_and_report(config, out)
    print(f"\nReports written to {out}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
