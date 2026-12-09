"""Run the Week 5 siloed baseline from the project root with the project environment:

    .venv\\Scripts\\python.exe run_baseline.py

Order of work:
    1. Replay the hand-checked trace. Stop if any day disagrees.
    2. Simulate the baseline on the base data, the two other capacity levels and the realistic
       preset, check every plan, and cost it two ways.
    3. Compare with the LP and 4b, read from results/lp and results/milp. Run run_milp.py first.
    4. Order-size sensitivity, then tables, charts and a summary in results/baseline.
Exits with status 1 if the trace or any physical check fails. Service and ending-stock results
are outcomes of the rules, so they are reported, not enforced.

This baseline is provisional (schedule, Week 5). Don't claim savings from it before Week 9 re-costs
it on one cost basis with the integrated model.
--days 14: the 14-day case (H1-H4), compared with results/h14/milp; results in results/h14/baseline.
"""
import argparse
import sys
from dataclasses import replace
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from northstar import closing_value  # noqa: E402
from northstar.baseline import costing, examples, policy, reporting  # noqa: E402
from northstar.data import generate  # noqa: E402
from northstar.lp import data as lp_data  # noqa: E402
from northstar.milp import data as milp_data, results as milp_results, validation  # noqa: E402

OUTCOME_CHECKS = {"every market meets its fill-rate target", "every node ends the horizon at or above its target"}
DATASETS = {
    "base": {"label": "Base, C = 1.75"},
    "c150": {"label": "C = 1.5", "tightness": 1.5},
    "c200": {"label": "C = 2.0", "tightness": 2.0},
    "realistic_costs": {"label": "Realistic-cost preset", "preset": "realistic_costs"},
}


def csv(frame, path):
    frame.to_csv(path, index=False, lineterminator="\n")


def lane_table(preset=None):
    """Handling and trip cost per lane. No preset changes lanes."""
    lanes = pd.read_csv(ROOT / "data" / "final" / "lanes.csv")
    return dict(zip(lanes.lane_id, lanes.road_miles)), dict(zip(lanes.lane_id, lanes.cost_per_case)), dict(zip(lanes.lane_id, lanes.cost_per_trip))


def run_case(inst, setup, settings):
    miles, handling, trip = lane_table()
    sim = policy.simulate(inst, setup, settings, miles=miles)
    sol = costing.as_solution(inst, setup, sim)
    checks = validation.validate(inst, setup, sol, require_proof=False)
    truck_total, truck_parts = costing.whole_truck_cost(sol, sim, handling, trip)
    return sim, sol, checks, truck_total, truck_parts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=21, choices=[14, 21])
    days = ap.parse_args().days
    config = generate.load_config(ROOT)
    out = ROOT / "results" / ("h14/baseline" if days != 21 else "baseline")
    milp_dir = ROOT / "results" / ("h14/milp" if days != 21 else "milp")
    (out / "figures").mkdir(parents=True, exist_ok=True)
    settings = policy.PolicySettings(**config["baseline"]["settings"])

    trace, trace_ok = examples.check_hand_trace()
    csv(trace, out / "hand_trace.csv")
    print(trace.to_string(index=False))
    if not trace_ok:
        print("The hand-checked trace failed. The full instance was not run.")
        sys.exit(1)

    milp = pd.read_csv(milp_dir / "comparison_all_cases.csv")
    rows, checks_rows, parts_rows, closing_rows = [], [], [], []
    all_ok = True
    kept = {}
    for case, spec in DATASETS.items():
        inst = lp_data.truncate(lp_data.load_instance(ROOT, config, tightness=spec.get("tightness"), preset=spec.get("preset")), days)
        setup = milp_data.load_setup_data(ROOT, config, spec.get("tightness"), spec.get("preset"))
        sim, sol, checks, truck_total, truck_parts = run_case(inst, setup, settings)
        physical_ok = all(c.passed for c in checks if c.name not in OUTCOME_CHECKS and c.group != "Solver")
        all_ok = all_ok and physical_ok
        for c in checks:
            if c.group == "Solver":
                continue
            kind = "outcome of the rules" if c.name in OUTCOME_CHECKS else "physical rule"
            checks_rows.append({"case": spec["label"], "kind": kind, "group": c.group, "check": c.name, "passed": c.passed, "detail": c.detail})
        metrics = milp_results.metrics(inst, setup, sol)
        fill = 1 - sim.shortages.groupby("node_id")["shortage"].sum() / sim.shortages.groupby("node_id")["demand"].sum()
        last = inst.horizon
        end = sim.inventory[sim.inventory["day"] == last]
        short_end = sum(max(inst.ending_stock.get((r.node_id, r.product_id), 0.0) - r.cases, 0.0) for r in end.itertuples())
        above_end = sum(max(r.cases - inst.ending_stock.get((r.node_id, r.product_id), 0.0), 0.0) for r in end.itertuples())
        loads = sim.loads
        compare = milp[milp["Case"] == spec["label"]].set_index("Model")["objective"]
        row = {
            "Case": spec["label"], "Per-case cost": sol.objective, "Whole-truck cost": truck_total,
            "LP": compare.get("Continuous LP"), "4b MILP": compare.get("4b MILP: changeovers"),
            "Baseline above 4b (per-case)": sol.objective / compare.get("4b MILP: changeovers") - 1 if "4b MILP: changeovers" in compare else None,
            **{k: metrics[k] for k in ("cost_production", "cost_holding", "cost_transport", "cost_overtime", "cost_shortage", "cost_setup_or_changeover", "changeovers", "overtime_hours", "line_utilization", "average_stock_cases", "average_stock_plant", "average_stock_dc", "average_stock_market", "lost_sales_cases")},
            "Lowest market fill": float(fill.min()), "Production (cases)": float(sim.production["cases"].sum()), "Demand (cases)": float(sim.shortages["demand"].sum()),
            "Ending shortfall vs targets (cases)": short_end, "Ending stock above targets (cases)": above_end,
            "Trips paid": sum(sim.trips.values()), "Truck space used": float(loads["cases"].sum() / loads["capacity"].sum()),
            "Lane-days with full trucks": int((loads["cases"] >= loads["capacity"] - 1e-6).sum()), "Lane-days": len(loads),
            "Physical checks": "all pass" if physical_ok else "FAIL",
        }
        rows.append(row)
        # Closing-stock value, by one rule for every plan (M14). The LP and 4b plans are read from
        # results/milp, written by run_milp.py for the same data.
        plans = {
            "Continuous LP": (compare.get("Continuous LP"), pd.read_csv(milp_dir / case / "lp" / "inventory_trajectories.csv")),
            "4b MILP": (compare.get("4b MILP: changeovers"), pd.read_csv(milp_dir / case / "changeovers" / "inventory_trajectories.csv")),
            "Siloed baseline": (sol.objective, sim.inventory),
        }
        for plan, (operating, inventory) in plans.items():
            closing = closing_value.evaluate(inst, inventory)
            closing_rows.append({"Case": spec["label"], "Plan": plan, "Operating cost": operating, "Closing stock value": closing["closing_stock_value"],
                                 "Net cost": operating - closing["closing_stock_value"], "Stock above last-day targets (cases)": closing["ending_surplus_cases"],
                                 "Ending service gap (cases)": closing["ending_shortfall_cases"]})
        for basis, parts in (("per-case", {**sol.base.costs}), ("whole-truck", truck_parts)):
            parts_rows.append({"Case": spec["label"], "Basis": basis, **parts, "Total": sum(parts.values())})
        folder = out / case
        folder.mkdir(parents=True, exist_ok=True)
        milp_results.write_tables(inst, setup, sol, folder)
        csv(sim.orders.round(4), folder / "orders.csv")
        csv(sim.loads.round(4), folder / "truck_loads.csv")
        csv(pd.DataFrame([{"Lane": lane, "Trucks per day": n, "Trips paid": sim.trips[lane]} for lane, n in sim.network.trucks.items()]), folder / "truck_schedule.csv")
        kept[case] = {"inst": inst, "setup": setup, "sim": sim, "sol": sol}
        print(f"{spec['label']:24s} per-case {sol.objective:13,.2f}  whole-truck {truck_total:13,.2f}  changeovers {metrics['changeovers']:3d}  lowest fill {fill.min():.4f}  physical checks {'pass' if physical_ok else 'FAIL'}", flush=True)

    comparison = pd.DataFrame(rows)
    csv(comparison, out / "comparison.csv")
    csv(pd.DataFrame(parts_rows), out / "cost_parts.csv")
    csv(pd.DataFrame(checks_rows), out / "checks_all.csv")
    closing = pd.DataFrame(closing_rows)
    csv(closing, out / "closing_value.csv")
    # The optimized plans are required to meet every day 21 target, so their service gap must be zero.
    gaps = closing[closing["Plan"] != "Siloed baseline"]["Ending service gap (cases)"].max()
    all_ok = all_ok and gaps <= 1e-4

    # How much does the order size (W3) matter?
    inst, setup = kept["base"]["inst"], kept["base"]["setup"]
    rows = []
    for days in config["baseline"]["order_days_sensitivity"]:
        trial = replace(settings, order_days_market=days, order_days_dc=days)
        sim, sol, checks, truck_total, _ = run_case(inst, setup, trial)
        physical_ok = all(c.passed for c in checks if c.name not in OUTCOME_CHECKS and c.group != "Solver")
        all_ok = all_ok and physical_ok
        metrics = milp_results.metrics(inst, setup, sol)
        fill = 1 - sim.shortages.groupby("node_id")["shortage"].sum() / sim.shortages.groupby("node_id")["demand"].sum()
        rows.append({"Order size (days of mean demand)": days, "Per-case cost": sol.objective, "Whole-truck cost": truck_total, "Holding": metrics["cost_holding"], "Overtime": metrics["cost_overtime"],
                     "Changeovers": metrics["changeovers"], "Average stock": metrics["average_stock_cases"], "Lost cases": metrics["lost_sales_cases"], "Lowest market fill": float(fill.min()), "Physical checks": "all pass" if physical_ok else "FAIL"})
    sensitivity = pd.DataFrame(rows)
    csv(sensitivity, out / "order_size_sensitivity.csv")

    reporting.write_figures(kept, comparison, ROOT, out / "figures", milp_dir)
    reporting.write_summary(out, comparison, pd.DataFrame(parts_rows), sensitivity, kept["base"]["sim"], closing)
    print(f"\nReports written to {out}")
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
