"""Additional Task 1: late delivery and customer churn. Run from the project root with the project environment.

    .venv\\Scripts\\python.exe run_late_delivery.py --solve   also solve Layer 5 with late delivery (about an hour) and save it
    .venv\\Scripts\\python.exe run_late_delivery.py           everything else, and re-check the saved Layer 5 plan

Every run:
    1. Regression: with late delivery switched off, the LP and 4b reproduce their existing objectives.
    2. Base case with late delivery on: the LP and 4b, checked with the separate validators.
    3. Sensitivity on 4b (the owner's choice): late penalties x0.5, x1, x2; churn probabilities x0.5, x1, x2;
       CLV at 4 and 12 times the contribution margin. One change at a time from the base settings.
    4. Layer 5 with late delivery, from its saved plan, compared with Task 6's saved plan.
Exit status 1 if any check fails.
--days 14: the 14-day case (H1-H4). The "existing" objectives are the 14-day LP and 4b (results/h14/lp,
results/h14/milp) and Task 6's 14-day plan (results/h14/integrated); results in results/h14/late_delivery.
"""
import argparse
import sys
from dataclasses import replace
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from northstar import late_report  # noqa: E402
from northstar.data import generate  # noqa: E402
from northstar.integrated import data as int_data, results as int_results, solve as staged, validation as int_validation  # noqa: E402
from northstar.lp import data as lp_data, model as lp_model, results as lp_results, solver as lp_solver, validation as lp_validation  # noqa: E402
from northstar.milp import data as milp_data, model as milp_model, results as milp_results, solver, validation as milp_validation  # noqa: E402

EXISTING = {"Continuous LP": 534614.3314, "4b MILP": 549590.2971}


def existing_h14():
    """The 14-day LP (Task 2) and 4b (Task 5) objectives, read from their result files."""
    lp = pd.read_csv(ROOT / "results" / "h14" / "lp" / "comparison_14_vs_21.csv").query("Case == 'base' and Days == 14")["Objective"].iloc[0]
    fb = pd.read_csv(ROOT / "results" / "h14" / "milp" / "comparison_base.csv").set_index("Model").loc["4b MILP: changeovers", "objective"]
    return {"Continuous LP": float(lp), "4b MILP": float(fb)}


def csv(frame, path):
    frame.to_csv(path, index=False, lineterminator="\n")


def solve_lp(inst):
    m = lp_model.build_model(inst)
    report = lp_solver.solve(m)
    sol = lp_results.extract(m, inst, report)
    return report, sol, lp_validation.validate_solution(inst, sol)


def solve_4b(inst, setup, settings):
    m = milp_model.build(inst, setup, milp_model.CHANGEOVER)
    report = solver.solve(m, settings["time_limit_seconds"], settings["mip_gap"], threads=settings["threads"], max_nodes=settings["max_nodes"])
    sol = milp_results.extract(m, inst, report, milp_model.CHANGEOVER)
    return report, sol, milp_validation.validate(inst, setup, sol, require_proof=False)


def values_from_plan(sol, inst, setup, res):
    """Variable values for a saved Layer 5 plan, so it can start a search in the late-delivery model.

    Every case it served counts as on time. Running hours per shift aren't saved, so they are rebuilt
    by filling each open shift up to what its crew allows, in shift order, until the day's hours are covered.
    """
    b = sol.milp.base
    values = {
        "make": {(r.node_id, r.product_id, r.day): r.cases for r in b.production.itertuples()},
        "ship": {(r.lane_id, r.product_id, r.ship_day): r.cases for r in b.shipments.itertuples()},
        "stock": {(r.node_id, r.product_id, r.day): r.cases for r in b.inventory.itertuples()},
        "short": {(r.node_id, r.product_id, r.day): r.shortage for r in b.shortages.itertuples()},
        "overtime": {(r.node_id, r.day): r.hours for r in b.overtime.itertuples()},
        "line_state": dict(sol.milp.state), "changeover": dict(sol.milp.moves),
        "shift_open": dict(sol.shifts), "workers": dict(sol.workers), "trips": dict(sol.trips), "extra_trucks": dict(sol.extra),
        "deliver": {(r.node_id, r.product_id, r.day, j): (r.demand - r.shortage if j == 0 else 0.0) for r in b.shortages.itertuples() for j in range(inst.late.grace + 1)},
    }
    run = {}
    for p in inst.plants:
        for t in inst.periods:
            need = sum(inst.hours_per_case[p, f] * values["make"][p, f, t] for f in inst.families)
            need += sum(setup.changeover_hours[p, f, g] * round(sol.milp.moves.get((p, f, g, t), 0.0)) for f in inst.families for g in inst.families if f != g)
            need -= values["overtime"].get((p, t), 0.0)
            for k in res.shifts:
                cap = min(res.shift_hours[p, k] * round(sol.shifts[p, k, t]), res.shift_hours[p, k] * round(sol.workers[p, k, t]) / res.crew[p])
                run[p, k, t] = max(0.0, min(cap, need))
                need -= run[p, k, t]
    values["run_hours"] = run
    return values


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--solve", action="store_true", help="also solve Layer 5 with late delivery (about an hour)")
    parser.add_argument("--days", type=int, default=21, choices=[14, 21])
    args = parser.parse_args()
    global EXISTING
    h14 = args.days != 21
    if h14:
        EXISTING = existing_h14()
    cut = lambda i: lp_data.truncate(i, args.days)
    config = generate.load_config(ROOT)
    cfg, msettings, isettings = config["late_delivery"], config["milp"], config["integrated"]
    out = ROOT / ("results/h14/late_delivery" if h14 else cfg["results_dir"])
    task6_plan = ROOT / "results" / ("h14/integrated" if h14 else "integrated") / "plans" / "integrated.json"
    (out / "plans").mkdir(parents=True, exist_ok=True)
    ok = True
    checks_rows, base_rows = [], []

    def record(label, checks, report_ok=True):
        nonlocal ok
        for c in checks:
            checks_rows.append({"plan": label, "group": c.group, "check": c.name, "passed": c.passed, "detail": c.detail})
        ok = ok and report_ok and all(c.passed for c in checks)

    base = cut(lp_data.load_instance(ROOT, config))
    late = lp_data.with_late_delivery(base, config)
    setup = milp_data.load_setup_data(ROOT, config)

    # 1. Regression with late delivery off.
    regression = []
    r_lp, _, _ = solve_lp(base)
    r_4b, _, _ = solve_4b(base, setup, msettings)
    for name, value in (("Continuous LP", r_lp.objective), ("4b MILP", r_4b.objective)):
        same = abs(value - EXISTING[name]) <= 1e-3
        ok = ok and same
        regression.append({"Model": name, "Existing objective": EXISTING[name], "Late delivery switched off": value, "Same": "Yes" if same else "NO"})

    # 2. Base case with late delivery on.
    for name, (report, sol, checks) in (("Continuous LP", solve_lp(late)), ("4b MILP", solve_4b(late, setup, msettings))):
        record(f"{name}, late delivery on", checks, report.is_optimal)
        row = {"Plan": name, **late_report.measures(late, sol.base if hasattr(sol, "base") else sol, report.objective, (sol.base if hasattr(sol, "base") else sol).costs)}
        row["Existing objective (late off)"] = EXISTING[name]
        row["Change"] = report.objective - EXISTING[name]
        base_rows.append(row)
        plan = sol.base if hasattr(sol, "base") else sol
        folder = out / ("lp" if name == "Continuous LP" else "fourb")
        lp_results.write_tables(plan, folder)
        by_market, by_family = late_report.breakdowns(late, plan)
        csv(by_market, folder / "by_market.csv")
        csv(by_family, folder / "by_family.csv")
        csv(late_report.late_by_due_day(plan), folder / "late_by_due_day.csv")
        regression.append({"Model": f"{name}, late delivery on", "Existing objective": EXISTING[name], "Late delivery switched off": None, "Same": f"change {report.objective - EXISTING[name]:+,.2f}"})

    # 3. Sensitivity on 4b: one change at a time.
    sens = cfg["sensitivity"]
    cases = [("Base settings", 1.0, 1.0, cfg["clv_margin_multiple"])]
    cases += [(f"Late penalties x{p:g}", p, 1.0, cfg["clv_margin_multiple"]) for p in sens["penalty_multipliers"] if p != 1]
    cases += [(f"Churn probabilities x{c:g}", 1.0, c, cfg["clv_margin_multiple"]) for c in sens["churn_multipliers"] if c != 1]
    cases += [(f"CLV {v:g} x margin (illustrative)", 1.0, 1.0, v) for v in sens["clv_margin_multiples"] if v != cfg["clv_margin_multiple"]]
    sens_rows = []
    for label, pm, cm, clv in cases:
        inst = lp_data.with_late_delivery(base, config, pm, cm, clv)
        report, sol, checks = solve_4b(inst, setup, msettings)
        record(f"4b sensitivity: {label}", checks, report.is_optimal or (report.gap is not None and report.gap <= msettings["allowed_stopped_gap"]))
        meas = late_report.measures(inst, sol.base, report.objective, sol.base.costs)
        sens_rows.append({"Case": label, "Penalty x": pm, "Churn x": cm, "CLV x margin": clv, "Total objective": report.objective,
                          "On-time fill rate": meas["On-time fill rate"], "Eventual fill rate": meas["Eventual fill rate"], "Late cases": meas["Late cases"],
                          "Lost cases": meas["Lost"], "Late-delivery cost": meas["Total late-delivery penalty"], "Expected churn cost": meas["Total expected churn cost"],
                          "Lost-sales cost": meas["Total lost-sales penalty"], "Status": report.status, "Gap": report.gap})
    csv(pd.DataFrame(sens_rows), out / "sensitivity_4b.csv")

    # 4. Layer 5 with late delivery.
    inst5 = lp_data.with_late_delivery(cut(lp_data.load_instance(ROOT, config, options=replace(lp_data.base_options(config), trip_cost_share=False))), config)
    share5 = late
    res = int_data.load_resources(ROOT, config, inst5)
    plan_path = out / "plans" / "integrated_late.json"
    if args.solve:
        stages = staged.solve_staged(inst5, setup, res, isettings, inst_with_share=share5)
        b_model, b_report = stages["B"]
        # Task 6's saved plan is also a valid plan here (every case on time), so Stage C starts from the
        # better of the two. The answer can then never be worse than the plan without late delivery.
        task6, _ = int_results.load_plan(task6_plan)
        task6_values = values_from_plan(task6, inst5, setup, res)
        task6_cost = task6.objective
        if task6_cost < b_report.objective:
            start, start_cost, start_name = task6_values, task6_cost, "Task 6 integrated plan, all on time"
        else:
            start, start_cost, start_name = staged.snapshot(b_model), b_report.objective, "Stage B"
        c_model, c_report, kept = staged.solve_stage_c(inst5, setup, res, isettings, start, start_cost)
        sol5 = int_results.extract(c_model, inst5, c_report)
        int_results.save_plan(sol5, plan_path, c_report)
        pd.DataFrame([{"Stage": "B (plan, then truck)", "Objective": b_report.objective, "Gap": b_report.gap, "Nodes": b_report.nodes, "Seconds": b_report.seconds},
                      {"Stage": "C (integrated)", "Objective": c_report.objective, "Bound": c_report.bound, "Gap": c_report.gap, "Nodes": c_report.nodes, "Seconds": c_report.seconds, "Started from": start_name, "Start plan kept": kept}]).to_csv(out / "layer5_solver.csv", index=False, lineterminator="\n")
    if plan_path.exists():
        sol5, info = int_results.load_plan(plan_path)
        checks = int_validation.validate(inst5, setup, res, sol5, require_proof=info["status"] == "optimal")
        if info["status"] != "optimal":
            checks = [c for c in checks if c.name != "solver proved optimality"]
        record("Layer 5 integrated, late delivery on", checks)
        costs = {**sol5.milp.base.costs, **sol5.costs}
        row = {"Plan": "Layer 5 integrated", **late_report.measures(inst5, sol5.milp.base, sol5.objective, costs)}
        task6, _ = int_results.load_plan(task6_plan)
        row["Existing objective (late off)"] = task6.objective
        row["Change"] = sol5.objective - task6.objective
        row["Solver gap"] = info["gap"]
        base_rows.append(row)
        folder = out / "layer5"
        int_results.write_tables(inst5, setup, res, sol5, folder)
        by_market, by_family = late_report.breakdowns(inst5, sol5.milp.base)
        csv(by_market, folder / "by_market.csv")
        csv(by_family, folder / "by_family.csv")
        csv(late_report.late_by_due_day(sol5.milp.base), folder / "late_by_due_day.csv")
        t6 = {"Plan": "Layer 5 integrated, late off (Task 6)", **late_report.measures(cut(lp_data.load_instance(ROOT, config, options=replace(lp_data.base_options(config), trip_cost_share=False))), task6.milp.base, task6.objective, {**task6.milp.base.costs, **task6.costs})}
        base_rows.append(t6)

    # Cost parts must add up to the objective, for every plan.
    base_table = pd.DataFrame(base_rows)
    reconcile = [{"Plan": r["Plan"], "Objective": r["Total objective"], "Cost parts sum": r["Cost parts sum"], "Reconciles": abs(r["Total objective"] - r["Cost parts sum"]) <= max(1e-3, 1e-7 * abs(r["Total objective"]))} for r in base_rows]
    ok = ok and all(x["Reconciles"] for x in reconcile)
    csv(pd.DataFrame(regression), out / "regression.csv")
    csv(base_table, out / "base_case.csv")
    csv(pd.DataFrame(reconcile), out / "cost_reconciliation.csv")
    csv(pd.DataFrame(checks_rows), out / "checks_all.csv")
    print(pd.DataFrame(regression).to_string(index=False))
    print(base_table[["Plan", "Total objective", "On-time fill rate", "Eventual fill rate", "Late cases", "Lost", "Total late-delivery penalty", "Total expected churn cost", "Total lost-sales penalty"]].to_string(index=False))
    print(pd.DataFrame(sens_rows)[["Case", "Total objective", "On-time fill rate", "Late cases", "Lost cases", "Late-delivery cost", "Expected churn cost"]].to_string(index=False))
    print(f"Checks: {sum(x['passed'] for x in checks_rows)} of {len(checks_rows)} passed; reconciliation {'all pass' if all(x['Reconciles'] for x in reconcile) else 'FAIL'}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
