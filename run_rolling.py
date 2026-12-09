"""Task 9 (Layer 8): rolling-horizon control and operational simulation. See docs/rolling_horizon.md.

    python run_rolling.py              re-checks saved results and redoes tables and plots (no solver needed)
    python run_rolling.py --solve      runs the one-shot plan, the 5 experiments and the scalability sweep
    python run_rolling.py --days 14 [--solve]   the 14-day case (H1-H4, H5-H6): same rules on days 1-14,
                                       results in results/h14/rolling, no scalability sweep (already 7/14/21)

Experiments (R2): normal, high (x1.15), low (x0.85), outage (P1 down days 8-11), combined (high + outage),
all from scenario 2's realized demand. Policies: rolling horizon (7-day window, re-solved daily), one-shot
plan, siloed rules. Experiments run side by side (--workers / N_JOBS). Exits 1 if any check fails.
"""
import argparse
import multiprocessing
import os
import platform
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402

from northstar.data import generate, validate  # noqa: E402
from northstar.integrated import data as int_data  # noqa: E402
from northstar.lp import data as lp_data  # noqa: E402
from northstar.lp.validation import Check  # noqa: E402
from northstar.milp import data as milp_data  # noqa: E402
from northstar.milp import solver  # noqa: E402
from northstar.rolling import experiments as ex  # noqa: E402
from northstar.rolling import policies, reporting  # noqa: E402
from northstar.rolling import simulator as sim  # noqa: E402
from northstar.rolling import window as win  # noqa: E402
from northstar.stochastic import scenarios as sc  # noqa: E402

POLICIES = ("Rolling horizon", "One-shot", "Siloed rules")


def csv(frame, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, lineterminator="\n")


def road_miles(config):
    t = validate.load_tables(ROOT / config["paths"]["final_dir"])
    return dict(zip(t["lanes"]["lane_id"], t["lanes"]["road_miles"].astype(float)))


def scalability(inst, setup, res, forecast, cfg, s):
    """Layer 5 (with late delivery) on 7, 14 and 21 days from the forecast: size, time and gap (research question 6)."""
    rows = []
    state = sim.initial_state(inst, setup)
    for H in cfg["scalability_horizons"]:
        current = {(k, f, t): forecast[k, f, t] for k in inst.markets for f in inst.families for t in inst.periods}
        inst_w, setup_w, res_w, frac, busy, backlog, _ = win.window_instance(inst, setup, res, 1, H, current, state)
        m = win.build_window_model(inst_w, setup_w, res_w, frac, busy, backlog, s)
        r = solver.solve(m, cfg["scalability_seconds"], s["mip_gap"], threads=s.get("threads") or None, engine=s["engine"])
        rows.append({"Horizon (days)": H, "Variables": m.nvariables(), "Constraints": m.nconstraints(), "Status": r.status, "Objective": r.objective,
                     "Bound": r.bound, "Gap": r.gap, "Seconds": round(r.seconds, 1), "Engine": s["engine"]})
        print(f"  scalability {H} days: {r.status}, gap {r.gap}, {r.seconds:.0f} s", flush=True)
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--solve", action="store_true")
    ap.add_argument("--engine", choices=["highs", "gurobi", "cplex"], default=None)
    ap.add_argument("--workers", type=int, default=None, help="experiments run side by side (N_JOBS)")
    ap.add_argument("--experiments", default=None, help="comma-separated subset, e.g. normal,outage")
    ap.add_argument("--seconds-scale", type=float, default=1.0, help="multiply every time limit (quick tests)")
    ap.add_argument("--skip-scalability", action="store_true")
    ap.add_argument("--out", default=None)
    ap.add_argument("--days", type=int, default=21, choices=[14, 21], help="planning horizon: 21 = Task 9 as run; 14 = the 14-day case")
    args = ap.parse_args()

    config = generate.load_config(ROOT)
    cfg = dict(config["rolling"])
    s = {**config["stochastic"], "shift_tiebreak": config["integrated"]["shift_tiebreak"], "mip_gap": cfg["mip_gap"], "overflow_penalty": cfg["overflow_penalty"]}
    if args.engine:
        s["engine"] = args.engine
    for k in ("window_seconds", "oneshot_seconds", "scalability_seconds"):
        cfg[k] *= args.seconds_scale
    workers = args.workers if args.workers is not None else int(s.get("parallel_workers") or 1)
    s["threads"] = max(1, (os.cpu_count() or 2) // max(workers, 1))
    h14 = args.days != 21
    out = (ROOT / "results" / "h14" / "rolling" if h14 else ROOT / cfg["results_dir"]) / (args.out or "")
    if h14:
        args.skip_scalability = True

    inst = lp_data.with_late_delivery(lp_data.load_instance(ROOT, config, options=replace(lp_data.base_options(config), trip_cost_share=False)), config)
    inst = lp_data.truncate(inst, args.days)  # unchanged for 21 days
    setup = milp_data.load_setup_data(ROOT, config)
    res = int_data.load_resources(ROOT, config, inst)
    forecast = dict(inst.demand)
    scenarios = sc.load_scenarios(ROOT, config)
    inputs = ex.experiment_inputs(cfg, scenarios, inst.horizon)
    if args.experiments:
        inputs = {k: v for k, v in inputs.items() if k in args.experiments.split(",")}
    miles = road_miles(config)
    checks = []
    add = lambda group, name, passed, detail="": checks.append(Check(group, name, bool(passed), str(detail)))

    # Checks that need no solver: experiment definitions and the baseline regression.
    base = next(x for x in scenarios if x.id == cfg["base_scenario"])
    normal = sorted((x for x in scenarios if not x.outage), key=lambda x: sum(x.demand.values()))
    add("Experiments", "base scenario is the lower median of the no-outage scenarios by total demand (R2)", normal[len(normal) // 2 - 1].id == base.id, f"scenario {base.id}")
    for name, (dem, outs) in inputs.items():
        mult = config["rolling"]["experiments"][name]["demand_multiplier"]
        add("Experiments", f"{name}: demand = scenario {base.id} x {mult:g}", all(abs(dem[k] - base.demand[k] * mult) < 1e-9 for k in dem))
        add("Experiments", f"{name}: outages last 2-4 days inside the horizon", all(2 <= b - a + 1 <= 4 and 1 <= a and b <= inst.horizon for _, a, b in outs), str(outs))
    led, _ = policies.run_siloed(inst, setup, res, forecast, forecast, [], miles)
    from northstar.baseline import policy as bp

    week5 = bp.simulate(inst, setup, miles=miles)
    lost5 = float(week5.shortages["shortage"].sum())
    add("Baseline", "siloed baseline on the forecast with no outage reproduces Week 5's lost sales", abs(sum(d["lost_cases"] for d in led.days) - lost5) < 1e-6, f"{lost5:,.4f} cases")

    results_path = out / "ledgers.json"
    if args.solve:
        meta = {"days": inst.horizon, "engine": s["engine"], "machine": platform.node(), "cores": os.cpu_count(), "workers": workers, "when": datetime.now().isoformat(timespec="seconds")}
        print(f"One-shot plan: Layer 5 for {inst.horizon} days from the forecast ({cfg['oneshot_seconds']:.0f} s)", flush=True)
        plans, report = policies.solve_oneshot(inst, setup, res, forecast, cfg, {**s, "threads": os.cpu_count()})
        print(f"  one-shot plan: {report.status}, objective {report.objective:,.2f}, gap {report.gap}", flush=True)
        jobs = [(name, inst, setup, res, forecast, dem, outs, plans, report, miles, cfg, s) for name, (dem, outs) in inputs.items()]
        print(f"Running {len(jobs)} experiments, {workers} at a time, {s['threads']} threads per solve", flush=True)
        if workers > 1 and len(jobs) > 1:
            with ProcessPoolExecutor(max_workers=min(workers, len(jobs)), mp_context=multiprocessing.get_context("spawn")) as pool:
                done = list(pool.map(ex.run_experiment, *zip(*jobs)))
        else:
            done = [ex.run_experiment(*j) for j in jobs]
        results = dict(done)
        ex.save(results_path, results)
        pd.DataFrame([meta]).to_csv(out / "run_info.csv", index=False)
        if not args.skip_scalability:
            print("Scalability sweep (research question 6)", flush=True)
            csv(scalability(inst, setup, res, forecast, cfg, {**s, "threads": os.cpu_count()}), out / "scalability.csv")
    elif results_path.exists():
        results = ex.load(results_path)
        print(f"Saved results reloaded: {', '.join(results)}", flush=True)
    else:
        print("No saved results yet: run with --solve on the machine with the solver", flush=True)
        results = None

    if results:
        rows = []
        for name, pols in results.items():
            for pol, (ledger, end_stock) in pols.items():
                row = {"Experiment": name, **sim.summarize(ledger, inst, pol, res.truck_capacity)}
                row["Closing stock (cases)"] = sum(end_stock.values())
                rows.append(row)
                cin, cout = ex.conservation(inst, ledger, end_stock)
                add("Accounts", f"{name} / {pol}: cases in = cases out (opening + production = delivered + closing)", abs(cin - cout) <= 1e-4 * max(1.0, cin), f"in {cin:,.2f}, out {cout:,.2f}")
                dem = sum(d["demand"] for d in ledger.days)
                served = sum(d["on_time"] + d["late_cases"] + d["lost_cases"] for d in ledger.days)
                add("Accounts", f"{name} / {pol}: every case of demand is served on time, late, or lost, once", abs(dem - served) <= 1e-4 * max(1.0, dem), f"demand {dem:,.2f}, accounted {served:,.2f}")
                realized = sum(inputs[name][0].values()) if name in inputs else dem
                add("Accounts", f"{name} / {pol}: demand faced = the experiment's realized demand", abs(dem - realized) <= 1e-4 * max(1.0, realized), f"{dem:,.2f} vs {realized:,.2f}")
                if pol == "Rolling horizon":
                    add("Solves", f"{name}: rolling plan solved on all {inst.horizon} days", len(ledger.solves) == inst.horizon and all(x[2] is not None for x in ledger.solves), f"{len(ledger.solves)} solves")
        summary = pd.DataFrame(rows)
        csv(summary, out / "summary.csv")
        csv(pd.DataFrame([{"Experiment": e, "Policy": p, **d} for e, pols in results.items() for p, (led, _) in pols.items() for d in led.days]), out / "daily.csv")
        csv(pd.DataFrame([{"Experiment": e, "Day": d, "Status": st, "Objective": ob, "Gap": g, "Seconds": sec} for e, pols in results.items() for (d, st, ob, g, sec) in pols["Rolling horizon"][0].solves]), out / "rolling_solves.csv")
        csv(pd.DataFrame([{"Experiment": e, "Day": d, "Cases changed": c, "Changeovers changed": n} for e, pols in results.items() for (d, c, n) in pols["Rolling horizon"][0].plan_changes]), out / "plan_changes.csv")
        reporting.comparison_charts(summary, out / "figures")
        reporting.daily_chart(results, out / "figures" / "cumulative_cost.png")
        print(summary[["Experiment", "Policy", "Total realized cost", "Fill rate (eventual)", "Lost sales (cases)"]].to_string(index=False), flush=True)

    frame = pd.DataFrame([{"group": c.group, "check": c.name, "passed": c.passed, "detail": c.detail} for c in checks])
    csv(frame, out / "checks_all.csv")
    failed = frame[~frame["passed"]]
    print(f"Checks: {len(frame) - len(failed)} of {len(frame)} passed", flush=True)
    for r in failed.head(20).itertuples():
        print(f"  FAIL {r.group}: {r.check} ({r.detail})")
    sys.exit(1 if len(failed) else 0)


if __name__ == "__main__":
    main()
