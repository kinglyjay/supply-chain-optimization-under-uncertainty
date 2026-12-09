"""Run Layer 4 from the project root with the project environment:

    .venv\\Scripts\\python.exe run_milp.py

Order of work:
    1. Hand examples, the one-day logic table and enumeration. Stop if any disagrees.
    2. Compare the LP, 4a and 4b on the base case, and validate every plan.
    3. Run the comparison cases: C, realistic costs, big-M, changeover cost, and setup time in 4a.
    4. Write tables, schedules and charts to results/milp.
Exits with status 1 if anything fails. Solves stop at a node limit with fixed threads, so results do not depend on
machine speed. A stopped plan is reported with its proven gap and is never called optimal. It fails the
run if it is a base-case model, or if its gap is above milp.allowed_stopped_gap.
--days 14: the 14-day case (H1-H4), results in results/h14/milp.
"""
import argparse
import sys
from dataclasses import replace
from pathlib import Path
from statistics import median

import pandas as pd
import pyomo.environ as pyo

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from northstar.data import generate  # noqa: E402
from northstar.lp import data as lp_data, model as lp_model, results as lp_results, solver as lp_solver  # noqa: E402
from northstar.milp import bounds, data as milp_data, examples, model, reporting, results, solver, validation  # noqa: E402

LABEL = {"lp": "Continuous LP", model.SETUP: "4a MILP: setups", model.CHANGEOVER: "4b MILP: changeovers"}


def csv(frame, path):
    frame.to_csv(path, index=False, lineterminator="\n")


def solve_case(inst, setup, mode, settings, m_kind="tight", time_limit=None, must_end_where_started=False):
    """Build, solve and validate one MILP. Returns everything the tables need."""
    m = model.build(inst, setup, mode, m_kind)
    if must_end_where_started:
        for p in inst.plants:
            for f in inst.families:
                m.line_state[p, f, inst.horizon + 1].fix(1 if setup.initial_setup[p] == f else 0)
    root_bound = solver.relaxation_bound(m)
    report = run_solver(m, settings, time_limit=time_limit)
    if not report.has_solution:
        return {"model": m, "report": report, "root_bound": root_bound, "solution": None, "checks": []}
    sol = results.extract(m, inst, report, mode)
    return {"model": m, "report": report, "root_bound": root_bound, "solution": sol, "checks": validation.validate(inst, setup, sol, require_proof=False)}


def run_solver(m, settings, gap=None, time_limit=None):
    return solver.solve(m, time_limit or settings["time_limit_seconds"], settings["mip_gap"] if gap is None else gap, threads=settings["threads"], max_nodes=settings["max_nodes"])


def solve_lp(inst):
    m = lp_model.build_model(inst)
    report = lp_solver.solve(m)
    if not report.is_optimal:
        raise RuntimeError(f"LP not optimal: {report.status}")
    return m, report, results.from_lp(lp_results.extract(m, inst, report))


def row_for(case, label, inst, setup, sol, report, root_bound=None):
    row = {"Case": case, "Model": label, **results.metrics(inst, setup, sol)}
    row.update({
        "status": report.status, "seconds": report.seconds, "nodes": getattr(report, "nodes", None),
        "best_bound": getattr(report, "bound", None), "gap": getattr(report, "gap", None),
        "root_relaxation": root_bound, "root_gap": (sol.objective - root_bound) / sol.objective if root_bound else None,
    })
    return row


def run_validation_suite(out):
    ok = True
    rows = []
    for ex in examples.all_examples():
        m = model.build(ex.instance, ex.setup, ex.mode)
        report = solver.solve(m, gap=0.0)
        sol = results.extract(m, ex.instance, report, ex.mode)
        fails = [c for c in validation.validate(ex.instance, ex.setup, sol) if not c.passed]
        count = sum(round(v) for v in (sol.setups or sol.moves).values())
        match = abs(report.objective - ex.expected_objective) < 1e-6 and count == ex.expected_changeovers and not fails
        ok = ok and match
        rows.append({"Example": ex.name, "Hand answer": ex.expected_objective, "Solver answer": report.objective, "Hand count": ex.expected_changeovers, "Solver count": count, "Match": "Yes" if match else "NO", "Working": ex.working})
    hand = pd.DataFrame(rows)
    csv(hand, out / "hand_examples.csv")
    print(hand[["Example", "Hand answer", "Solver answer", "Match"]].to_string(index=False), flush=True)

    logic = pd.DataFrame(examples.logic_table())
    csv(logic, out / "logic_table.csv")
    ok = ok and (logic["Match"] == "Yes").all()
    print(f"Logic table: {(logic['Match'] == 'Yes').sum()} of {len(logic)} rows match the physical rule", flush=True)

    rows = []
    two_plants = examples.tiny_instance(3, {(examples.A, 3): 15, (examples.B, 3): 20}, capacity=20, plants=("P1", "P2"))
    cases = [*examples.random_instances(), ("Two plants: 3 days, capacity 20", two_plants, examples.tiny_setup(start=examples.A, plants=("P1", "P2")))]
    for name, inst, setup in cases:
        for mode, search in ((model.CHANGEOVER, examples.enumerate_changeover), (model.SETUP, examples.enumerate_setup)):
            if mode == model.SETUP and len(inst.plants) > 1:
                continue  # 4,096 LPs add nothing to the one-plant cases
            report = solver.solve(model.build(inst, setup, mode), gap=0.0)
            best, count = search(inst, setup)
            match = abs(report.objective - best) < 1e-6
            ok = ok and match
            rows.append({"Instance": name, "Model": LABEL[mode], "MILP objective": report.objective, "Best of all schedules": best, "Schedules enumerated": count, "Match": "Yes" if match else "NO"})
    enumeration = pd.DataFrame(rows)
    csv(enumeration, out / "enumeration.csv")
    print(f"Enumeration: {(enumeration['Match'] == 'Yes').sum()} of {len(enumeration)} agree", flush=True)
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=21, choices=[14, 21])
    days = ap.parse_args().days
    config = generate.load_config(ROOT)
    settings = config["milp"]
    out = ROOT / ("results/h14/milp" if days != 21 else settings["results_dir"])
    (out / "figures").mkdir(parents=True, exist_ok=True)

    if not run_validation_suite(out):
        print("A validation test failed. The full instance was not run.")
        sys.exit(1)

    all_rows, all_checks = [], []
    all_ok = True

    def record(case, label, run, must_prove=False, experiment=False):
        nonlocal all_ok
        report = run["report"]
        proof_ok = experiment or report.is_optimal or (not must_prove and report.gap is not None and report.gap <= settings["allowed_stopped_gap"])
        all_ok = all_ok and proof_ok and all(c.passed for c in run["checks"])
        all_checks.append({"case": case, "model": label, "group": "Solver", "check": "proved optimal within the gap target, or stopped within the allowed gap", "passed": proof_ok,
                           "detail": f"status {report.status}; proven gap {report.gap}; nodes {report.nodes}; allowed if stopped {'any: this run measures how hard the formulation is' if experiment else 'none: must prove' if must_prove else settings['allowed_stopped_gap']}"})
        for c in run["checks"]:
            all_checks.append({"case": case, "model": label, "group": c.group, "check": c.name, "passed": c.passed, "detail": c.detail})
        print(f"{case:18s} {label:24s} {report.status:12s} obj {report.objective or float('nan'):12,.2f} gap {report.gap if report.gap is not None else float('nan'):.1e} {report.seconds:7.1f}s  checks {sum(c.passed for c in run['checks'])}/{len(run['checks'])}", flush=True)

    # Comparison cases: every dataset gets the same three models.
    datasets = {
        "base": {"label": "Base, C = 1.75"},
        "c150": {"label": "C = 1.5", "tightness": 1.5},
        "c200": {"label": "C = 2.0", "tightness": 2.0},
        "realistic_costs": {"label": "Realistic-cost preset", "preset": "realistic_costs"},
    }
    solved = {}
    for case, spec in datasets.items():
        inst = lp_data.truncate(lp_data.load_instance(ROOT, config, tightness=spec.get("tightness"), preset=spec.get("preset")), days)
        setup = milp_data.load_setup_data(ROOT, config, spec.get("tightness"), spec.get("preset"))
        _, lp_report, lp_sol = solve_lp(inst)
        all_rows.append(row_for(spec["label"], LABEL["lp"], inst, setup, lp_sol, lp_report))
        solved[case] = {"inst": inst, "setup_data": setup, "lp": lp_sol}
        folder_of = {model.SETUP: "setups", model.CHANGEOVER: "changeovers"}
        results.write_tables(inst, setup, lp_sol, _folder(out / case / "lp"))
        for mode in (model.SETUP, model.CHANGEOVER):
            run = solve_case(inst, setup, mode, settings)
            record(spec["label"], LABEL[mode], run, must_prove=case == "base")
            if run["solution"] is None:
                continue
            all_rows.append(row_for(spec["label"], LABEL[mode], inst, setup, run["solution"], run["report"], run["root_bound"]))
            results.write_tables(inst, setup, run["solution"], _folder(out / case / folder_of[mode]))
            solved[case][mode] = run["solution"]
            solved[case][f"{mode}_model"] = run["model"]
    comparison = pd.DataFrame(all_rows)
    csv(comparison, out / "comparison_all_cases.csv")
    base_table = comparison[comparison["Case"] == datasets["base"]["label"]].reset_index(drop=True)
    csv(base_table, out / "comparison_base.csv")

    inst, setup = solved["base"]["inst"], solved["base"]["setup_data"]

    # Solver runtime: repeat the three base models, because a single time is noisy.
    timing = []
    for label, build in (("Continuous LP", lambda: lp_model.build_model(inst)), (LABEL[model.SETUP], lambda: model.build(inst, setup, model.SETUP)), (LABEL[model.CHANGEOVER], lambda: model.build(inst, setup, model.CHANGEOVER))):
        times, objectives = [], []
        for _ in range(settings["timing_repeats"]):
            m = build()
            done = lp_solver.solve(m) if label == "Continuous LP" else run_solver(m, settings)
            times.append(done.seconds)
            objectives.append(done.objective)
        repeatable = max(objectives) - min(objectives) <= 1e-6
        all_ok = all_ok and repeatable
        count = lambda kind: sum(1 for v in m.component_data_objects(pyo.Var) if (v.is_binary() if kind == "binary" else not v.is_binary()))
        timing.append({"Model": label, "Binary variables": count("binary"), "Continuous variables": count("continuous"), "Constraints": sum(1 for _ in m.component_data_objects(pyo.Constraint)), "Median seconds": median(times), "Fastest": min(times), "Slowest": max(times), "Repeats": len(times), "Objective spread across repeats": max(objectives) - min(objectives), "Same objective every time": "Yes" if repeatable else "NO"})
    csv(pd.DataFrame(timing), out / "model_size_and_runtime.csv")

    # Big-M: the same model with three choices of M. A weak formulation may fail to finish, which is the
    # point of this experiment. The test is that its proven interval still contains the tight optimum.
    rows = []
    for mode in (model.SETUP, model.CHANGEOVER):
        tight_optimum = solved["base"][mode].objective
        for kind, name in (("tight", "Tight: capacity and need"), ("capacity", "Capacity only"), ("loose", f"Arbitrary constant {bounds.LOOSE_M:,.0f}")):
            run = solve_case(inst, setup, mode, settings, kind, settings["bigm_time_limit_seconds"])
            record(f"Big-M {kind}", LABEL[mode], run, experiment=True)
            report = run["report"]
            allowance = settings["mip_gap"] * tight_optimum
            consistent = report.bound - allowance <= tight_optimum <= report.objective + allowance
            all_ok = all_ok and consistent
            rows.append({"Model": LABEL[mode], "M": name, "Objective": report.objective, "Proven bound": report.bound, "Gap at stop": report.gap, "Root relaxation": run["root_bound"], "Root gap": (tight_optimum - run["root_bound"]) / tight_optimum, "Nodes": report.nodes, "Seconds": report.seconds, "Status": report.status, "Tight optimum inside proven interval": "Yes" if consistent else "NO"})
    bigm = pd.DataFrame(rows)
    csv(bigm, out / "bigm_comparison.csv")

    m_rows = []
    for p in inst.plants:
        reach = bounds.earliest_arrival(inst, p)
        for f in inst.families:
            for t in inst.periods:
                cap, need = bounds.capacity_limit(inst, p, f), bounds.need_limit(inst, p, f, t, reach)
                m_rows.append({"Plant": p, "Family": f, "Day": t, "Capacity limit": round(cap, 2), "Need limit": round(need, 2), "M used": round(min(cap, need), 2), "Limit that binds": "capacity" if cap <= need else "need"})
    csv(pd.DataFrame(m_rows), out / "tight_bounds.csv")

    # Why are there so few changeovers? Scale the changeover cost, keeping its time.
    rows = []
    for multiple in settings["changeover_cost_multipliers"]:
        scaled = replace(setup, changeover_cost={k: v * multiple for k, v in setup.changeover_cost.items()})
        run = solve_case(inst, scaled, model.CHANGEOVER, settings)
        record(f"Cost x {multiple:g}", LABEL[model.CHANGEOVER], run)
        row = results.metrics(inst, scaled, run["solution"])
        rows.append({"Changeover cost multiplier": multiple, "F1 to F2 at P1": round(scaled.changeover_cost["P1", "F1", "F2"], 2), "F2 to F1 at P1": round(scaled.changeover_cost["P1", "F2", "F1"], 2), "Changeovers": row["changeovers"], "Changeover cost": row["cost_setup_or_changeover"], "Transport cost": row["cost_transport"], "Holding cost": row["cost_holding"], "Production cost": row["cost_production"], "Total cost": row["objective"], "Gap": run["report"].gap, "Seconds": run["report"].seconds, "Status": run["report"].status})
    sweep = pd.DataFrame(rows)
    csv(sweep, out / "changeover_cost_sweep.csv")

    # 4a with setup time: the base 4a charges cost only, because the data gives no setup time.
    timed = milp_data.with_mean_setup_hours(setup)
    run = solve_case(inst, timed, model.SETUP, settings)
    record("4a with setup time", LABEL[model.SETUP], run)
    csv(pd.DataFrame([{"Case": "4a with setup time = mean changeover time into the family", **{k: v for k, v in results.metrics(inst, timed, run["solution"]).items()}, "gap": run["report"].gap, "seconds": run["report"].seconds, "status": run["report"].status}]), out / "setup_time_sensitivity.csv")

    # R10 (starting setups) is a provisional assumption, and default D4 leaves the final state free.
    # The base plan keeps each plant on its starting family, so test how much that choice matters.
    rows = []
    starts = {
        "As assumed: P1 on F1, P2 on F2": {"P1": "F1", "P2": "F2"},
        "Swapped: P1 on F2, P2 on F1": {"P1": "F2", "P2": "F1"},
        "Both on F1": {"P1": "F1", "P2": "F1"},
        "Both on F2": {"P1": "F2", "P2": "F2"},
    }
    for case in ("base", "realistic_costs"):
        data_inst, data_setup = solved[case]["inst"], solved[case]["setup_data"]
        runs = [(name, replace(data_setup, initial_setup=start), False) for name, start in starts.items()]
        runs.append(("As assumed, and each line must end where it started", data_setup, True))
        for name, trial, must_end in runs:
            run = solve_case(data_inst, trial, model.CHANGEOVER, settings, must_end_where_started=must_end)
            record(f"{case}: {name}", LABEL[model.CHANGEOVER], run)
            row = results.metrics(data_inst, trial, run["solution"])
            rows.append({"Data": datasets[case]["label"], "Case": name, "Changeovers": row["changeovers"], "Total cost": row["objective"], "Changeover cost": row["cost_setup_or_changeover"], "Transport cost": row["cost_transport"], "Holding cost": row["cost_holding"], "Production cost": row["cost_production"],
                         "P1 F1": row["production_P1_F1"], "P1 F2": row["production_P1_F2"], "P2 F1": row["production_P2_F1"], "P2 F2": row["production_P2_F2"], "Gap": run["report"].gap, "Seconds": run["report"].seconds, "Status": run["report"].status})
    start_table = pd.DataFrame(rows)
    csv(start_table, out / "starting_setup_sensitivity.csv")

    # Switching off the block must give back the LP exactly.
    rows = []
    free_setup = replace(setup, setup_cost={k: 0.0 for k in setup.setup_cost})
    free_change = replace(setup, changeover_cost={k: 0.0 for k in setup.changeover_cost}, changeover_hours={k: 0.0 for k in setup.changeover_hours})
    lp_objective = solved["base"]["lp"].objective
    for name, mode, data in (("4a with zero setup cost", model.SETUP, free_setup), ("4b with zero changeover cost and time", model.CHANGEOVER, free_change)):
        run = solve_case(inst, data, mode, settings)
        record(name, LABEL[mode], run)
        difference = abs(run["report"].objective - lp_objective)
        passed = difference <= settings["mip_gap"] * lp_objective
        all_ok = all_ok and passed
        rows.append({"Case": name, "LP objective": lp_objective, "MILP objective": run["report"].objective, "Difference": difference, "Allowed": settings["mip_gap"] * lp_objective, "Match": "Yes" if passed else "NO"})
    csv(pd.DataFrame(rows), out / "block_off_check.csv")

    # Fix each plan's binaries and re-solve as an LP: the continuous part must already be optimal.
    rows = []
    for mode, var_name in ((model.SETUP, "setup"), (model.CHANGEOVER, "changeover")):
        m = solved["base"][f"{mode}_model"]
        original = solved["base"][mode].objective
        variables = [v for v in m.component_data_objects(pyo.Var) if v.is_binary()]
        for v in variables:
            v.fix(round(pyo.value(v)))
        report = run_solver(m, settings, gap=0.0)
        difference = original - report.objective
        passed = report.is_optimal and -1e-6 <= difference <= settings["mip_gap"] * original
        all_ok = all_ok and passed
        rows.append({"Model": LABEL[mode], "MILP objective": original, "With decisions fixed": report.objective, "Difference": difference, "Match": "Yes" if passed else "NO"})
        for v in variables:
            v.unfix()
    csv(pd.DataFrame(rows), out / "fixed_binary_check.csv")

    # What would the LP's production plan cost if setups or changeovers were really charged?
    rows = []
    lp_sol = solved["base"]["lp"]
    plan = {(r.node_id, r.product_id, r.day): max(r.cases, 0.0) for r in lp_sol.base.production.itertuples()}
    for mode in (model.SETUP, model.CHANGEOVER):
        m = model.build(inst, setup, mode, "capacity")
        for key, cases in plan.items():
            m.make[key].fix(cases)
        report = run_solver(m, settings)
        own = solved["base"][mode].objective
        if report.has_solution:
            sol = results.extract(m, inst, report, mode)
            metrics = results.metrics(inst, setup, sol)
            rows.append({"Model": LABEL[mode], "Status": report.status, "LP plan's cost when charged": report.objective, "Setups": metrics["paid_setups"], "Changeovers": metrics["changeovers"], "Setup or changeover cost": metrics["cost_setup_or_changeover"], "Overtime hours": metrics["overtime_hours"], "Cost of this model's own plan": own, "Saving from planning with it": report.objective - own})
            all_ok = all_ok and report.is_optimal and report.objective >= own - settings["mip_gap"] * own
        else:
            rows.append({"Model": LABEL[mode], "Status": report.status, "LP plan's cost when charged": None, "Setups": None, "Changeovers": None, "Setup or changeover cost": None, "Overtime hours": None, "Cost of this model's own plan": own, "Saving from planning with it": None})
    charged = pd.DataFrame(rows)
    csv(charged, out / "lp_plan_charged.csv")

    csv(pd.DataFrame(all_checks), out / "checks_all.csv")

    # Charts.
    fig_dir = out / "figures"
    base = solved["base"]
    reporting.cost_figure(base_table, fig_dir / "cost_by_part.png")
    reporting.production_figure(base_table, inst, fig_dir / "production_by_plant_family.png")
    reporting.inventory_figure({LABEL["lp"]: base["lp"], LABEL[model.SETUP]: base[model.SETUP], LABEL[model.CHANGEOVER]: base[model.CHANGEOVER]}, inst, fig_dir / "inventory_by_tier.png")
    reporting.schedule_figure({LABEL[k]: results.line_schedule(inst, setup, base[k]) for k in ("lp", model.SETUP, model.CHANGEOVER)}, inst, fig_dir / "schedule_base.png", "Production schedule in line hours: base case, C = 1.75")
    real = solved["realistic_costs"]
    reporting.schedule_figure({LABEL[k]: results.line_schedule(real["inst"], real["setup_data"], real[k]) for k in ("lp", model.SETUP, model.CHANGEOVER)}, real["inst"], fig_dir / "schedule_realistic.png", "Production schedule in line hours: realistic-cost preset")
    reporting.state_figure({
        "Base, C = 1.75": results.line_schedule(inst, setup, base[model.CHANGEOVER]),
        "C = 1.5": results.line_schedule(solved["c150"]["inst"], solved["c150"]["setup_data"], solved["c150"][model.CHANGEOVER]),
        "Realistic-cost preset": results.line_schedule(real["inst"], real["setup_data"], real[model.CHANGEOVER]),
    }, inst, fig_dir / "line_state.png", "Line configuration in the 4b plans")
    reporting.sweep_figure(sweep, fig_dir / "changeover_cost_sweep.png")

    write_summary(out, comparison, pd.DataFrame(timing), bigm, sweep, start_table, charged, datasets)
    print(f"\nReports written to {out}")
    sys.exit(0 if all_ok else 1)


def write_summary(out, comparison, timing, bigm, sweep, starts, charged, datasets):
    table = reporting.md_table
    money, whole = ",.0f", ",.0f"
    def models(frame):
        view = pd.DataFrame({
            "Case": frame["Case"], "Model": frame["Model"], "Total cost": frame["objective"], "Above LP": frame["objective"] / frame.groupby("Case")["objective"].transform("first") - 1,
            "Production": frame["cost_production"], "Transport": frame["cost_transport"], "Holding": frame["cost_holding"], "Setup or changeover": frame["cost_setup_or_changeover"], "Overtime": frame["cost_overtime"],
            "Setups": frame["paid_setups"], "Changeovers": frame["changeovers"], "Family-days made": frame["production_family_days"], "Days making both": frame["days_making_both_families"], "Line use": frame["line_utilization"], "Overtime hours": frame["overtime_hours"], "Average stock": frame["average_stock_cases"], "Closing stock value": frame["closing_stock_value"], "Net cost": frame["net_cost"], "Gap": frame["gap"], "Seconds": frame["seconds"], "Status": frame["status"],
        })
        return table(view, {"Total cost": money, "Above LP": "+.1%", "Production": money, "Transport": money, "Holding": money, "Setup or changeover": money, "Overtime": money, "Line use": ".1%", "Overtime hours": ".2f", "Average stock": whole, "Closing stock value": money, "Net cost": money, "Gap": ".1e", "Seconds": ".2f"})
    production = comparison[["Case", "Model", "production_P1_F1", "production_P1_F2", "production_P2_F1", "production_P2_F2", "utilization_P1", "utilization_P2", "average_stock_plant", "average_stock_dc", "average_stock_market"]]
    production = production.rename(columns={"production_P1_F1": "P1 F1", "production_P1_F2": "P1 F2", "production_P2_F1": "P2 F1", "production_P2_F2": "P2 F2", "utilization_P1": "P1 use", "utilization_P2": "P2 use", "average_stock_plant": "Stock: plants", "average_stock_dc": "Stock: DCs", "average_stock_market": "Stock: markets"})
    lines = [
        "# Layer 4 results", "",
        "Generated by `run_milp.py`, so every number here comes from this run. The reading of these results is in `docs/milp_formulation.md`.", "",
        "CU is a synthetic cost unit. Line use is production and changeover hours over regular line hours. Stock is the average end-of-day total, in cases.", "",
        "## Model comparison", "", models(comparison), "",
        "## Production and capacity by plant", "", table(production, {"P1 F1": whole, "P1 F2": whole, "P2 F1": whole, "P2 F2": whole, "P1 use": ".1%", "P2 use": ".1%", "Stock: plants": whole, "Stock: DCs": whole, "Stock: markets": whole}), "",
        "## Model size and runtime, base case", "", table(timing, {"Median seconds": ".2f", "Fastest": ".2f", "Slowest": ".2f", "Objective spread across repeats": ".2e"}), "",
        "## Choice of M, base case", "", table(bigm, {"Objective": ",.2f", "Proven bound": ",.2f", "Gap at stop": ".1e", "Root relaxation": ",.2f", "Root gap": ".1%", "Seconds": ".2f"}), "",
        "## Changeover cost sweep, 4b, base case", "", table(sweep, {"Changeover cost": money, "Transport cost": money, "Holding cost": money, "Production cost": money, "Total cost": money, "Gap": ".1e", "Seconds": ".2f"}), "",
        "## Starting setups and final state, 4b", "", table(starts, {"Total cost": money, "Changeover cost": money, "Transport cost": money, "Holding cost": money, "Production cost": money, "P1 F1": whole, "P1 F2": whole, "P2 F1": whole, "P2 F2": whole, "Gap": ".1e", "Seconds": ".2f"}), "",
        "## The LP's production plan when setups or changeovers are charged", "", table(charged, {"LP plan's cost when charged": ",.2f", "Setup or changeover cost": money, "Overtime hours": ".2f", "Cost of this model's own plan": ",.2f", "Saving from planning with it": ",.2f"}), "",
        "## Figures", "",
    ]
    lines += [f"![{name}](figures/{name}.png)" for name in ("cost_by_part", "production_by_plant_family", "schedule_base", "schedule_realistic", "line_state", "inventory_by_tier", "changeover_cost_sweep")]
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def _folder(path):
    path.mkdir(parents=True, exist_ok=True)
    return path


if __name__ == "__main__":
    main()
