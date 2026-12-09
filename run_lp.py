"""Run Layer 1 from the project root with the project environment:

    .venv\\Scripts\\python.exe run_lp.py

Order of work:
    1. Solve the hand-calculable examples. Stop if any disagrees with its worked answer.
    2. Show the empty-pipeline instance's status.
    3. Solve the full instance and each variant, and validate every solution.
    4. Write schedules, charts and reports to results/lp.
Exits with status 1 if anything fails.
"""
import sys
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pyomo.environ as pyo

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from northstar.data import generate  # noqa: E402
from northstar.lp import data as lp_data, examples, model, reporting, results, solver, validation  # noqa: E402

def build_variants(config):
    """Each comparison changes one thing from the agreed base case."""
    base = lp_data.base_options(config)
    return {
        "base": {"label": "Agreed base case"},
        "no_truck_cost": {"label": "Base without truck cost per case", "options": replace(base, trip_cost_share=False)},
        "no_ending_stock": {"label": "Base without the ending-stock rule", "options": replace(base, ending_stock=False)},
        "no_overtime": {"label": "Base without overtime", "options": replace(base, overtime=False)},
        "no_dock": {"label": "Base without dock limits", "options": replace(base, dock=False)},
        "tight_c150": {"label": "Base at C = 1.5", "tightness": 1.5},
        "loose_c200": {"label": "Base at C = 2.0", "tightness": 2.0},
        "realistic_costs": {"label": "Base with the realistic-cost preset", "preset": "realistic_costs"},
        "cost_share_70": {"label": "Base with unit costs at 70% of price", "preset": "cost_share_70"},
        "task2_literal": {"label": "Earlier version: Task 2 as written, with an opening pipeline", "options": lp_data.LPOptions(), "pipeline": "day1_forecast_from_nearest_dc"},
    }


def run_examples():
    rows, ok = [], True
    for ex in examples.all_examples():
        m = model.build_model(ex.instance)
        report = solver.solve(m)
        match = report.status == ex.expected_status
        if match and ex.expected_objective is not None:
            match = abs(report.objective - ex.expected_objective) < 1e-6
            variables = {"make": m.make, "ship": m.ship, "stock": m.stock, "short": m.short}
            if ex.instance.options.overtime:
                variables["overtime"] = m.overtime
            for (kind, key), expected in ex.expected_values.items():
                match = match and abs(pyo.value(variables[kind][key]) - expected) < 1e-6
            sol = results.extract(m, ex.instance, report)
            _, _, failed = validation.summarize(validation.validate_solution(ex.instance, sol))
            match = match and not failed
        rows.append({"Example": ex.name, "Hand answer": ex.expected_objective if ex.expected_objective is not None else "infeasible",
                     "Solver answer": report.objective if report.objective is not None else report.status, "Match": "Yes" if match else "NO", "Lesson": ex.lesson})
        ok = ok and match
    return pd.DataFrame(rows), ok


def main():
    config = generate.load_config(ROOT)
    out = ROOT / config["lp"]["results_dir"]
    out.mkdir(parents=True, exist_ok=True)

    example_table, examples_ok = run_examples()
    print(example_table[["Example", "Hand answer", "Solver answer", "Match"]].to_string(index=False))
    if not examples_ok:
        print("A hand example failed. The full instance was not run.")
        sys.exit(1)

    empty = lp_data.load_instance(ROOT, config, lp_data.LPOptions(), initial_pipeline="empty")
    empty_status = solver.solve(model.build_model(empty)).status
    print(f"\nNo market stock and an empty pipeline: {empty_status}")

    runs = {}
    all_passed = True
    for name, spec in build_variants(config).items():
        label = spec["label"]
        inst = lp_data.load_instance(ROOT, config, spec.get("options"), spec.get("tightness"), spec.get("pipeline"), spec.get("preset"))
        m = model.build_model(inst)
        report = solver.solve(m)
        if not report.is_optimal:
            print(f"{name}: {report.status}")
            runs[name] = {"label": label, "inst": inst, "report": report, "solution": None, "checks": []}
            all_passed = False
            continue
        ipm = solver.solve(model.build_model(inst), method="ipm")
        sol = results.extract(m, inst, report)
        checks = validation.validate_solution(inst, sol, cross_check_objective=ipm.objective)
        passed, total, failed = validation.summarize(checks)
        all_passed = all_passed and not failed
        results.write_tables(sol, out / name)
        runs[name] = {"label": label, "inst": inst, "report": report, "solution": sol, "checks": checks}
        print(f"{name:18s} {report.status:8s} objective {report.objective:14,.2f}  checks {passed}/{total}  {report.seconds:.2f}s")
        for c in failed:
            print(f"   FAIL [{c.group}] {c.name}: {c.detail}")

    # Machine-readable records for the project test log.
    example_table.to_csv(out / "hand_examples.csv", index=False, lineterminator="\n")
    pd.DataFrame([{"case": "No market stock and an empty pipeline", "expected": "infeasible", "status": empty_status}]).to_csv(out / "infeasibility_check.csv", index=False, lineterminator="\n")
    pd.DataFrame([
        {"case": name, "group": c.group, "check": c.name, "passed": c.passed, "detail": c.detail}
        for name, run in runs.items() for c in run["checks"]
    ]).to_csv(out / "checks_all.csv", index=False, lineterminator="\n")

    reporting.write_all(runs, example_table, empty_status, out)
    print(f"\nReports written to {out}")
    sys.exit(0 if all_passed else 1)


if __name__ == "__main__":
    main()
