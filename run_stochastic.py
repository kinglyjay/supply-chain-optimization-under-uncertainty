"""Task 7 (Layer 6): two-stage stochastic optimization. See docs/stochastic_formulation.md.

    .venv\\Scripts\\python.exe run_stochastic.py                 checks, scenarios, hand examples; re-checks saved plans
    .venv\\Scripts\\python.exe run_stochastic.py --solve         solves EV, EEV, WS and SP (hours; needs the solver in config)
    .venv\\Scripts\\python.exe run_stochastic.py --solve --engine highs --scenarios 5 --out provisional_highs_5
                                                               a smaller or provisional run, saved to its own folder

The plain run never solves the big problems, so it runs anywhere. It:
    1. writes the scenario tree, the scenario summary and the scenario figures, and checks the scenarios
    2. solves the two hand examples and compares them with the hand-worked answers
    3. checks every scenario is feasible (LP relaxation), with the forecast-only model as a cross-check
    4. if solved plans are saved, rebuilds them, re-checks every scenario's plan, and recomputes VSS and EVPI
Exits 1 if any check fails.
"""
import argparse
import math
import os
import platform
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402
import pyomo.environ as pyo  # noqa: E402

from northstar.data import generate, validate  # noqa: E402
from northstar.integrated import data as int_data  # noqa: E402
from northstar.lp import data as lp_data  # noqa: E402
from northstar.lp.validation import Check  # noqa: E402
from northstar.milp import data as milp_data  # noqa: E402
from northstar.milp import solver  # noqa: E402
from northstar.stochastic import examples, reporting  # noqa: E402
from northstar.stochastic import model as sm  # noqa: E402
from northstar.stochastic import results as sr  # noqa: E402
from northstar.stochastic import scenarios as sc  # noqa: E402
from northstar.stochastic import solve as ss  # noqa: E402
from northstar.stochastic import validation as sv  # noqa: E402

PROBLEMS = ("EV", "EEV", "WS", "SP")


def csv(frame, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, lineterminator="\n")


def scenario_checks(config, scenarios, tables, inst, groups=None):
    """The scenario overlay checks (Week 9): probabilities, outages, error growth, consistency with earlier layers."""
    out = []
    add = lambda name, passed, detail="": out.append(Check("Scenarios", name, bool(passed), str(detail)))
    probs = sum(s.probability for s in scenarios)
    add("scenario probabilities sum to 1", abs(probs - 1) <= 1e-9, f"{probs:.12f}")
    add("every scenario has a probability above 0", all(s.probability > 0 for s in scenarios))
    add(f"{config['stochastic']['scenario_count']} scenarios, as approved (B6)", len(scenarios) == config["stochastic"]["scenario_count"], f"{len(scenarios)} found")
    outs = [s.outage for s in scenarios if s.outage]
    add("every outage lasts 2-4 days (B5)", all(2 <= o.end - o.start + 1 <= 4 for o in outs), f"lengths {sorted(o.end - o.start + 1 for o in outs)}")
    add(f"every outage lies inside days 1-{inst.horizon} (O3)", all(o.start >= 1 and o.end <= inst.horizon for o in outs))
    add("at most one outage per scenario (O5)", len(outs) == len({s.id for s in scenarios if s.outage}))
    p_out = sum(s.probability for s in scenarios if s.outage)
    add("total outage probability is 20% (O1)", abs(p_out - config["approved_values"]["total_outage_probability"]) <= 1e-9, f"{p_out:.4f}")
    add("plant hours fall to zero during an outage (O4)", all(o.fraction == 0.0 for o in outs))
    ds = tables["demand_scenarios"]
    sigma = ds.groupby("day")["error_sigma_log"].mean()
    ratio = sigma.iloc[-1] / sigma.iloc[0]
    add("forecast error spread grows with the horizon", all(sigma.diff().dropna() > 0), f"day 21 / day 1 = {ratio:.4f}")
    add("error growth matches the imposed 1.25 (D10)", abs(ratio - config["approved_values"]["base_sigma_ratio_h21_to_h1"]) <= 0.01, f"{ratio:.4f}")
    first = ds[(ds["scenario_id"] == ds["scenario_id"].min()) & (ds["day"].astype(int) <= inst.horizon)]
    worst = max(abs(float(r.forecast_cases) - inst.demand[r.node_id, r.product_id, int(r.day)]) for r in first.itertuples())
    add("scenario forecasts equal the demand every earlier layer used", worst <= 1e-6, f"largest gap {worst:.2e}")
    add("forecast is the same in every scenario", ds.groupby(["node_id", "product_id", "day"])["forecast_cases"].nunique().max() == 1)
    horizon_days = set(tables["calendar"].query("period == 'horizon'")["day"].astype(int))
    add("scenarios cover only the 21 planning days, never history", set(ds["day"].astype(int)) == horizon_days)
    add("scenario demand is never negative", (ds["demand_cases"] >= 0).all())

    # Candidate groups: fixed before any run by a mechanical rule (owner's choice of 3 groups).
    groups = config["stochastic"].get("candidate_groups", []) if groups is None else groups
    if groups:
        by_id = {s.id: s for s in scenarios}
        normal = sorted((s for s in scenarios if not s.outage), key=lambda s: sum(s.demand.values()))  # over the horizon's days
        q = len(normal) // 4
        quarter = {s.id: min(i // q, 3) for i, s in enumerate(normal)}
        flat = [i for g in groups for i in g]
        add("candidate groups use known scenarios, none twice", set(flat) <= set(by_id) and len(flat) == len(set(flat)), f"{len(groups)} groups")
        ok = all(sum(1 for i in g if by_id[i].outage) == 1 and sorted(quarter[i] for i in g if not by_id[i].outage) == [0, 1, 2, 3] for g in groups)
        add("each candidate group has one outage scenario and one normal scenario from each demand quarter", ok,
            "; ".join(" ".join(str(i) for i in g) for g in groups))
    return out


def feasibility_checks(inst, setup, res, scenarios, s):
    """Every scenario has a plan when whole-number decisions are relaxed (necessary for feasibility). Fast."""
    out, rows = [], []
    for scen in scenarios:
        m = ss._block(inst, setup, res, scen, s)
        relaxed = pyo.TransformationFactory("core.relax_integer_vars").create_using(m)
        r = solver.solve(relaxed, 300, 1e-6, engine="highs")
        rows.append({"Scenario": scen.id, "LP relaxation": r.objective, "Status": r.status})
        out.append(Check("Feasibility", f"scenario {scen.id} has a plan with whole numbers relaxed", r.has_solution, r.status))
    return out, pd.DataFrame(rows)


def example_checks():
    out, rows = [], []
    for e in examples.all_examples():
        s = examples.SETTINGS
        ev = ss.solve_ev(e.instance, e.setup, e.resources, e.scenarios, s)
        eev = ss.evaluate(e.instance, e.setup, e.resources, e.scenarios, ev.stage1, s)
        ws = ss.wait_and_see(e.instance, e.setup, e.resources, e.scenarios, s)
        sp = ss.solve_sp(e.instance, e.setup, e.resources, e.scenarios, s, start=eev)
        vals = ss.values(ev, eev, ws, sp)
        for k, want in e.expected.items():
            out.append(Check("Hand examples", f"{e.name}: {k} = {want:g}", abs(vals[k] - want) <= 1e-6, f"obtained {vals[k]:.6f}"))
        for prob, shared in ((eev, True), (ws, False), (sp, True)):
            bad = [c for _, c in sv.validate_problem(e.instance, e.setup, e.resources, e.scenarios, prob, s, shared) if not c.passed]
            out.append(Check("Hand examples", f"{e.name}: every {prob.name} plan passes the independent checks", not bad, f"{len(bad)} failed" + (f", first: {bad[0].name}" if bad else "")))
        rows.append({"Example": e.name, **{k: vals[k] for k in ("EV", "EEV", "WS", "SP", "VSS", "EVPI")}, "Working": e.working})
    return out, pd.DataFrame(rows)


def report_problems(inst, setup, res, scenarios, s, probs, out_dir):
    """Validate saved or solved problems and write the comparison. Returns checks."""
    checks = []
    for name in ("EEV", "WS", "SP"):
        for sid, c in sv.validate_problem(inst, setup, res, scenarios, probs[name], s, shared_stage1=name != "WS"):
            checks.append(Check(f"{name}: {c.group}", f"{c.name}" + ("" if sid == "all" else f" (scenario {sid})"), c.passed, c.detail))
    # The EV plan is checked against mean demand. Its plant hours are expected hours, not an outage, so the outage checks don't apply.
    mean = sc.Scenario(0, 1.0, sc.mean_scenario(scenarios, inst.plants, inst.periods)[0])
    ev_checks = [c for c in sv.validate_scenario(inst, setup, res, mean, probs["EV"].runs[0].model, s) if c.group != "Outages"]
    checks += [Check(f"EV: {c.group}", c.name, c.passed, c.detail) for c in ev_checks]
    vals = ss.values(probs["EV"], probs["EEV"], probs["WS"], probs["SP"])
    checks += sv.ordering_checks(vals)
    csv(pd.DataFrame([{"Measure": k, "Value": v} for k, v in vals.items()]), out_dir / "values.csv")

    tables = {name: sr.scenario_table(probs[name], inst, res, scenarios) for name in ("EEV", "SP", "WS")}
    csv(pd.concat(tables.values()), out_dir / "scenario_costs.csv")
    expected = {f"{name} plan" if name != "WS" else "Perfect information (WS)": sr.expected_costs(t) for name, t in tables.items()}
    csv(pd.DataFrame(expected).reset_index().rename(columns={"index": "Measure"}), out_dir / "expected_costs.csv")
    for name in ("EV", "EEV", "SP"):
        csv(sr.stage1_table(probs[name], inst, res), out_dir / f"stage1_{name.lower()}.csv")
    rounding = []
    for name in ("EEV", "SP", "WS"):
        for scen in scenarios:
            rounding.append({"Problem": name, "Scenario": scen.id, "Probability": scen.probability, **sv.rounding(inst, res, probs[name].runs[scen.id].model)})
    rounding = pd.DataFrame(rounding)
    csv(rounding, out_dir / "truck_rounding.csv")
    # Group plans (sample-average approximation): each scored on every scenario.
    groups = []
    for name in sorted(n for n in probs if n.startswith("Group ")):
        p = probs[name]
        for sid, c in sv.validate_problem(inst, setup, res, scenarios, p, s, shared_stage1=True):
            checks.append(Check(f"{name}: {c.group}", c.name + ("" if sid == "all" else f" (scenario {sid})"), c.passed, c.detail))
        meta = p.extra.get("meta", {})
        groups.append({"Plan": name, "Group scenarios": " ".join(str(i) for i in meta.get("scenarios", [])), "Small problem objective": meta.get("small_objective"),
                       "Small problem bound": meta.get("small_bound"), "Small problem status": meta.get("small_status"),
                       "Expected cost on all scenarios": p.expected, "Saving vs EEV": probs["EEV"].expected - p.expected,
                       "Proven minimum saving vs EEV (EEV lower bound - plan cost)": probs["EEV"].lower - p.expected})
        checks.append(Check("Group plans", f"{name} costs no more than SP's plan (SP starts from the best plan)", probs["SP"].expected <= p.expected + 1e-6, f"group plan {p.expected:,.2f}, SP {probs['SP'].expected:,.2f}"))
    if groups:
        csv(pd.DataFrame(groups), out_dir / "group_plans.csv")
        vals["Best group plan"] = min(g["Expected cost on all scenarios"] for g in groups)
        vals["VSS proven minimum"] = vals["VSS low"]  # EEV's lower bound minus the SP plan's cost: holds whatever the gaps
        csv(pd.DataFrame([{"Measure": k, "Value": v} for k, v in vals.items()]), out_dir / "values.csv")

    measures = []
    for name in ("EEV", "SP", "WS"):
        part = rounding[rounding["Problem"] == name]
        measures.append({"Problem": name, "Simple rounding: expected cost added": float((part["Probability"] * part["added_cost"]).sum()),
                         "Scenarios within the premium limit after rounding": int(part["fits_limit"].sum()), "Scenarios": len(part),
                         "Expected extra trips (continuous)": float((part["Probability"] * part["extra_trips"]).sum())})
    # Whole-truck re-evaluation: the stage-1 plan fixed, recourse re-solved with whole extra trips and premium trucks.
    for name in ("EEV", "SP"):
        w = probs.get(f"{name} whole trucks")
        if w is not None:
            vals[f"{name} whole trucks"] = w.expected
            vals[f"{name} whole trucks lower bound"] = w.lower
            for sid, c in sv.validate_problem(inst, setup, res, scenarios, w, s, shared_stage1=True):
                checks.append(Check(f"{name} whole trucks: {c.group}", c.name + ("" if sid == "all" else f" (scenario {sid})"), c.passed, c.detail))
            whole = max((abs(pyo.value(v) - round(pyo.value(v))) for run in w.runs.values() for v in run.model.extra_trips.values()), default=0.0)
            checks.append(Check("Truck rounding", f"{name} plan re-solved with whole trucks: extra trips are whole", whole <= 1e-5, f"largest distance {whole:.2e}"))
    if "EEV whole trucks" in vals and "SP whole trucks" in vals:
        vals["VSS whole trucks"] = vals["EEV whole trucks"] - vals["SP whole trucks"]
        csv(pd.DataFrame([{"Measure": k, "Value": v} for k, v in vals.items()]), out_dir / "values.csv")
    csv(pd.DataFrame(measures), out_dir / "truck_rounding_summary.csv")
    solver_rows = [{"Problem": n, "Expected cost": probs[n].expected, "Lower bound": probs[n].lower, "Note": probs[n].note,
                    "Status": getattr(probs[n].report, "status", ""), "Gap": getattr(probs[n].report, "gap", None), "Seconds": getattr(probs[n].report, "seconds", None),
                    **probs[n].extra.get("meta", {})} for n in PROBLEMS]
    csv(pd.DataFrame(solver_rows), out_dir / "solver.csv")

    fig = out_dir / "figures"
    reporting.value_chart(vals, fig / "values.png")
    reporting.scenario_costs({"EEV plan": tables["EEV"], "SP plan": tables["SP"], "Perfect information (WS)": tables["WS"]}, fig / "scenario_costs.png")
    reporting.cost_parts(expected, fig / "cost_parts.png")
    return checks, vals


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--solve", action="store_true")
    ap.add_argument("--engine", choices=["highs", "gurobi", "cplex"], default=None)
    ap.add_argument("--scenarios", type=int, default=None, help="use the first n scenarios (probabilities rescaled)")
    ap.add_argument("--out", default=None, help="folder under results/stochastic for this run's plans and tables")
    ap.add_argument("--cores", type=int, default=None, help="use at most this many CPU cores in total (e.g. 20 on a shared server)")
    ap.add_argument("--workers", type=int, default=None, help="solves run side by side (overrides the config, e.g. 1 on a small machine)")
    ap.add_argument("--seconds-scale", type=float, default=1.0, help="multiply every time limit, for a quick provisional run")
    ap.add_argument("--skip-sp", action="store_true", help="stop after EV, EEV and WS")
    ap.add_argument("--days", type=int, default=21, choices=[14, 21], help="21 = Task 7 as run; 14 = the 14-day case (results/h14/stochastic)")
    args = ap.parse_args()

    config = generate.load_config(ROOT)
    s = dict(config["stochastic"])
    s["shift_tiebreak"] = config["integrated"]["shift_tiebreak"]
    if args.workers is not None:
        s["parallel_workers"] = s["group_workers"] = args.workers
        s["threads_per_solve"] = s["threads_per_group"] = max(1, (os.cpu_count() or 2) // max(args.workers, 1))
    if args.cores:
        # Stay within this many cores: single big solves get all of them; side-by-side solves get 4 each;
        # group problems share them (3 at a time in Task 7, up to 6 in Task 8).
        s["threads"] = args.cores
        s["parallel_workers"] = max(1, args.cores // 4)
        s["threads_per_solve"] = max(1, args.cores // s["parallel_workers"])
        s["group_workers"] = max(1, min(int(s.get("group_workers") or 1), args.cores // 2))
        s["threads_per_group"] = max(1, args.cores // s["group_workers"])
    if args.engine:
        s["engine"] = args.engine
    for k in ("ev_seconds", "recourse_seconds", "ws_seconds", "sp_seconds", "group_seconds"):
        s[k] = s[k] * args.seconds_scale
    h14 = args.days != 21
    if h14:
        s["candidate_groups"] = config["stochastic"]["candidate_groups_h14"]  # H7
    results = ROOT / ("results/h14/stochastic" if h14 else s["results_dir"])
    out_dir = results / args.out if args.out else results
    plans = out_dir / "plans"

    tables = validate.load_tables(ROOT / config["paths"]["final_dir"])
    inst = lp_data.truncate(lp_data.with_late_delivery(lp_data.load_instance(ROOT, config, options=replace(lp_data.base_options(config), trip_cost_share=False)), config), args.days)
    setup = milp_data.load_setup_data(ROOT, config)
    res = int_data.load_resources(ROOT, config, inst)
    H = inst.horizon if h14 else None
    all_scen = sc.load_scenarios(ROOT, config, horizon=H)
    scenarios = all_scen if args.scenarios is None else sc.load_scenarios(ROOT, config, count=args.scenarios, horizon=H)

    checks = scenario_checks(config, all_scen, tables, inst, s.get("candidate_groups", []))
    csv(sc.tree_table(all_scen), results / "scenario_tree.csv")
    csv(sc.scenario_summary(all_scen, inst.demand), results / "scenario_summary.csv")
    reporting.demand_fan(tables["demand_scenarios"], results / "figures" / "demand_scenarios.png")
    reporting.error_growth(tables["demand_scenarios"], results / "figures" / "error_growth.png")
    reporting.outage_timeline(all_scen, inst.plants, inst.horizon, results / "figures" / "outages.png")
    print("Scenarios written", flush=True)

    c, ex_table = example_checks()
    checks += c
    csv(ex_table, results / "hand_examples.csv")
    print("Hand examples:", "all pass" if all(x.passed for x in c) else "FAILURES", flush=True)

    c, feas = feasibility_checks(inst, setup, res, all_scen, s)
    checks += c
    csv(feas, results / "feasibility.csv")
    print("Feasibility:", sum(x.passed for x in c), "of", len(c), "scenarios", flush=True)

    probs = None
    if args.solve:
        meta = {"engine": s["engine"], "machine": platform.node(), "cores": os.cpu_count(), "when": datetime.now().isoformat(timespec="seconds"), "scenarios": len(scenarios)}
        print(f"Solving with {s['engine']} on {len(scenarios)} scenarios", flush=True)
        ev = ss.solve_ev(inst, setup, res, scenarios, s)
        print(f"EV {ev.expected:,.2f} ({ev.report.status}, gap {ev.report.gap})", flush=True)
        eev = ss.evaluate(inst, setup, res, scenarios, ev.stage1, s)
        print(f"EEV {eev.expected:,.2f} {eev.note}", flush=True)
        ws = ss.wait_and_see(inst, setup, res, scenarios, s)
        print(f"WS {ws.expected:,.2f}, bound {ws.lower:,.2f}", flush=True)
        probs = {"EV": ev, "EEV": eev, "WS": ws}
        best_start = eev
        for g, ids, small, scored in ss.group_candidates(inst, setup, res, scenarios, s, s.get("candidate_groups", []), eev):
            print(f"Group {g} {ids}: small problem {small['small_objective']:,.2f} ({small['small_status']}); scored on all {len(scenarios)} scenarios: {scored.expected:,.2f} {scored.note}", flush=True)
            scored.extra["group"] = {"group": g, "scenarios": ids, **small}
            probs[f"Group {g} plan"] = scored
            if scored.expected < best_start.expected:
                best_start = scored
        if not args.skip_sp:
            print(f"SP search starts from: {best_start.name} ({best_start.expected:,.2f})", flush=True)
            sp = ss.solve_sp(inst, setup, res, scenarios, s, start=best_start)
            print(f"SP {sp.expected:,.2f}, bound {sp.lower:,.2f} ({sp.report.status}) {sp.note}", flush=True)
            probs["SP"] = sp
            if s.get("whole_truck_check", True):
                for name, plan in (("EEV", ev.stage1), ("SP", sp.stage1)):
                    probs[f"{name} whole trucks"] = ss.evaluate(inst, setup, res, scenarios, plan, s, name=f"{name} whole trucks", whole=True)
                    print(f"{name} plan with whole trucks: {probs[f'{name} whole trucks'].expected:,.2f} {probs[f'{name} whole trucks'].note}", flush=True)
        for name, p in probs.items():
            p.extra["meta"] = {**meta, **p.extra.get("group", {})}
            sr.save_problem(p, plans / f"{name.lower().replace(' ', '_')}.json.gz", p.extra["meta"])
    elif (plans / "sp.json.gz").exists():
        probs = {n: sr.load_problem(plans / f"{n.lower()}.json.gz", inst, setup, res, scenarios, s) for n in PROBLEMS}
        extras = ["EEV whole trucks", "SP whole trucks"] + [f"Group {g} plan" for g in range(1, len(s.get("candidate_groups", [])) + 1)]
        for n in extras:
            path = plans / f"{n.lower().replace(' ', '_')}.json.gz"
            if path.exists():
                probs[n] = sr.load_problem(path, inst, setup, res, scenarios, s)
        print("Saved plans reloaded", flush=True)
    else:
        print("No saved plans yet: run with --solve on the machine with the solver", flush=True)

    if probs is not None and "SP" in probs:
        c, vals = report_problems(inst, setup, res, scenarios, s, probs, out_dir)
        checks += c
        print(f"VSS {vals['VSS']:,.2f} in [{vals['VSS low']:,.2f}, {vals['VSS high']:,.2f}]; EVPI {vals['EVPI']:,.2f} in [{vals['EVPI low']:,.2f}, {vals['EVPI high']:,.2f}]", flush=True)
    elif probs is not None:
        for name in ("EEV", "WS"):
            for sid, c in sv.validate_problem(inst, setup, res, scenarios, probs[name], s, shared_stage1=name != "WS"):
                checks.append(Check(f"{name}: {c.group}", c.name + ("" if sid == "all" else f" (scenario {sid})"), c.passed, c.detail))
        csv(pd.concat([sr.scenario_table(probs[n], inst, res, scenarios) for n in ("EEV", "WS")]), out_dir / "scenario_costs.csv")

    frame = pd.DataFrame([{"group": c.group, "check": c.name, "passed": c.passed, "detail": c.detail} for c in checks])
    csv(frame, out_dir / "checks_all.csv")
    failed = frame[~frame["passed"]]
    print(f"Checks: {len(frame) - len(failed)} of {len(frame)} passed", flush=True)
    for r in failed.head(20).itertuples():
        print(f"  FAIL {r.group}: {r.check} ({r.detail})")
    sys.exit(1 if len(failed) else 0)


if __name__ == "__main__":
    main()
