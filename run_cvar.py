"""Task 8 (Layer 7): CVaR-based risk-averse optimization. See docs/cvar_formulation.md.

    python run_cvar.py            checks; if Task 7 and Task 8 plans are saved, re-checks them and redoes the analysis
    python run_cvar.py --solve    builds the CVaR candidates (needs Task 7's saved plans and the solver in config)

Objective: expected cost + lambda x CVaR_95, lambda = 0, 0.25, 0.5, 1, 2 (Rockafellar-Uryasev).
Method (owner's choices C1-C4): for each lambda > 0, each of Task 7's 3 groups is solved as a small CVaR
problem; every new plan is scored on all 30 scenarios. The pool also holds Task 7's EEV, group and SP plans.
For each lambda the pool's best plan is chosen, with a proven lower bound over all possible plans.
Exits 1 if any check fails.
"""
import argparse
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

from northstar.data import generate  # noqa: E402
from northstar.integrated import data as int_data  # noqa: E402
from northstar.lp import data as lp_data  # noqa: E402
from northstar.lp.validation import Check  # noqa: E402
from northstar.milp import data as milp_data  # noqa: E402
from northstar.milp import solver  # noqa: E402
from northstar.stochastic import cvar_report as cr  # noqa: E402
from northstar.stochastic import examples, risk  # noqa: E402
from northstar.stochastic import results as sr  # noqa: E402
from northstar.stochastic import scenarios as sc  # noqa: E402
from northstar.stochastic import solve as ss  # noqa: E402
from northstar.stochastic import validation as sv  # noqa: E402

TASK7 = ("EEV", "Group 1 plan", "Group 2 plan", "Group 3 plan", "SP")


def csv(frame, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, lineterminator="\n")


def fname(name):
    return name.lower().replace(" ", "_").replace(".", "p") + ".json.gz"


def unit_checks():
    """Checks that need no saved plans: the hand example and the CVaR arithmetic, against independent methods."""
    out = []
    add = lambda name, passed, detail="": out.append(Check("Hand example and CVaR arithmetic", name, bool(passed), str(detail)))
    e = examples.all_examples()[0]
    s = examples.SETTINGS
    scen = [replace(e.scenarios[0], probability=0.8), replace(e.scenarios[1], probability=0.2)]
    sp0 = ss.solve_sp(e.instance, e.setup, e.resources, scen, s)
    sp1 = ss.solve_sp(e.instance, e.setup, e.resources, scen, s, lam=0.25, alpha=0.95)
    add("lambda 0: 1 worker, expected cost 27.2 (hand-worked)", abs(sp0.expected - 27.2) < 1e-6 and sum(sp0.stage1["workers"].values()) == 1, f"{sp0.expected:.4f}")
    add("lambda 0.25: 2 workers, objective 29.2 + 0.25 x 58 = 43.7 (hand-worked)", abs(sp1.extra["objective"] - 43.7) < 1e-6 and sum(sp1.stage1["workers"].values()) == 2, f"{sp1.extra['objective']:.4f}")
    costs = [ss.scenario_cost(sp1.runs[x.id]) for x in scen]
    add("model's CVaR (Rockafellar-Uryasev) = CVaR computed directly from the scenario costs", abs(pyo.value(sp1.extra["model"].cvar) - risk.cvar(costs, [0.8, 0.2], 0.95)) < 1e-6)
    add("30 equal scenarios: CVaR95 = (worst + half the second worst) / 1.5", abs(risk.cvar(list(range(1, 31)), [1 / 30] * 30, 0.95) - (30 + 14.5) / 1.5) < 1e-9)
    return out


def ru_lp_cvar(costs, probs, alpha):
    """CVaR by solving the Rockafellar-Uryasev LP on fixed costs, an independent check on the direct formula."""
    m = pyo.ConcreteModel()
    m.eta = pyo.Var()
    m.v = pyo.Var(range(len(costs)), domain=pyo.NonNegativeReals)
    m.c = pyo.Constraint(range(len(costs)), rule=lambda m, i: m.v[i] >= costs[i] - m.eta)
    m.total_cost = pyo.Objective(expr=m.eta + sum(p * m.v[i] for i, p in enumerate(probs)) / (1 - alpha))
    return solver.solve(m, 60, 1e-9, engine="highs").objective


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--solve", action="store_true")
    ap.add_argument("--engine", choices=["highs", "gurobi", "cplex"], default=None)
    ap.add_argument("--scenarios", type=int, default=None)
    ap.add_argument("--task7", default=None, help="folder under results/stochastic holding Task 7's plans (default: the main one)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--cores", type=int, default=None, help="use at most this many CPU cores in total (e.g. 20 on a shared server)")
    ap.add_argument("--workers", type=int, default=None, help="solves run side by side (overrides the config, e.g. 1 on a small machine)")
    ap.add_argument("--seconds-scale", type=float, default=1.0)
    ap.add_argument("--days", type=int, default=21, choices=[14, 21], help="21 = Task 8 as run; 14 = the 14-day case (results/h14/cvar, Task 7 plans from results/h14/stochastic)")
    args = ap.parse_args()

    config = generate.load_config(ROOT)
    s = {**config["stochastic"], "shift_tiebreak": config["integrated"]["shift_tiebreak"]}
    cv = config["cvar"]
    s["group_seconds"], s["recourse_seconds"] = cv["group_seconds"], cv["recourse_seconds"]
    s["group_workers"], s["threads_per_group"] = cv.get("group_workers", s.get("group_workers")), cv.get("threads_per_group", s.get("threads_per_group"))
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
    for k in ("group_seconds", "recourse_seconds"):
        s[k] *= args.seconds_scale
    lambdas, alpha, alpha_r = cv["lambdas"], cv["alpha"], cv["report_alpha"]
    h14 = args.days != 21
    out = ROOT / ("results/h14/cvar" if h14 else cv["results_dir"]) / (args.out or "")
    t7_plans = ROOT / ("results/h14/stochastic" if h14 else config["stochastic"]["results_dir"]) / (args.task7 or "") / "plans"
    plans = out / "plans"

    inst = lp_data.truncate(lp_data.with_late_delivery(lp_data.load_instance(ROOT, config, options=replace(lp_data.base_options(config), trip_cost_share=False)), config), args.days)
    setup = milp_data.load_setup_data(ROOT, config)
    res = int_data.load_resources(ROOT, config, inst)
    H = inst.horizon if h14 else None
    scenarios = sc.load_scenarios(ROOT, config, horizon=H) if args.scenarios is None else sc.load_scenarios(ROOT, config, count=args.scenarios, horizon=H)

    checks = unit_checks()
    print("CVaR hand example and arithmetic:", "all pass" if all(c.passed for c in checks) else "FAILURES", flush=True)
    if not (t7_plans / "sp.json.gz").exists():
        print(f"No Task 7 plans in {t7_plans}: run run_stochastic.py --solve first", flush=True)
        return finish(checks, out)

    pool = {n: sr.load_problem(t7_plans / fname(n), inst, setup, res, scenarios, s) for n in TASK7 if (t7_plans / fname(n)).exists()}
    ws = sr.load_problem(t7_plans / "ws.json.gz", inst, setup, res, scenarios, s)
    print(f"Task 7 plans loaded: {', '.join(pool)}", flush=True)
    meta_all = {}

    if args.solve:
        meta = {"engine": s["engine"], "machine": platform.node(), "cores": os.cpu_count(), "when": datetime.now().isoformat(timespec="seconds")}
        groups = config["stochastic"]["candidate_groups_h14" if h14 else "candidate_groups"]  # H7 on 14 days
        by_id = {x.id: x for x in scenarios}
        gs = {**s, "threads_per_solve": s.get("threads_per_group") or s.get("threads_per_solve")}
        jobs, labels = [], []
        for lam in [l for l in lambdas if l > 0]:
            for g, ids in enumerate(groups, start=1):
                members = [by_id[i] for i in ids if i in by_id]
                if not members:
                    continue
                sub = [replace(m, probability=1.0 / len(members)) for m in members]
                jobs.append((inst, setup, res, sub, gs, ss.to_start(pool["SP"], [m.id for m in members]), lam, alpha, int(s.get("group_workers") or 1) > 1))
                labels.append((lam, g, [m.id for m in members]))
        print(f"Solving {len(jobs)} small CVaR problems ({int(s.get('group_workers') or 1)} at a time)", flush=True)
        solved = ss._map(ss._group_job, jobs, int(s.get("group_workers") or 1))
        names = [f"lambda {lam:g} group {g} plan" for lam, g, _ in labels]
        print(f"Scoring {len(names)} plans on all {len(scenarios)} scenarios ({int(s.get('parallel_workers') or 1)} solves at a time)", flush=True)
        scored = ss.evaluate_many(inst, setup, res, scenarios, list(zip(names, [st for st, _ in solved])), s)
        for (lam, g, ids), (_, summary), name, p in zip(labels, solved, names, scored):
            p.extra["meta"] = {**meta, "lambda": lam, "group": g, "scenarios": ids, **summary,
                               "scoring_seconds": sum(r.report.seconds for r in p.runs.values())}
            sr.save_problem(p, plans / fname(name), p.extra["meta"])
            print(f"  {name}: expected {p.expected:,.2f} {p.note}", flush=True)
            pool[name] = p
    elif plans.exists():
        files = sorted(plans.glob("lambda_*.json.gz"))
        for f in files:
            p = sr.load_problem(f, inst, setup, res, scenarios, s)
            pool[p.name] = p
        print(f"Saved CVaR plans reloaded: {len(files)}", flush=True)

    # Re-check every candidate's plan with separate arithmetic.
    for name, p in pool.items():
        if name in TASK7 and name != "SP":
            continue  # Task 7's own run checks these
        results = sv.validate_problem(inst, setup, res, scenarios, p, s, shared_stage1=True)
        for sid, c in results:
            if not c.passed or sid == "all":
                checks.append(Check(f"{name}: {c.group}", c.name + ("" if sid == "all" else f" (scenario {sid})"), c.passed, c.detail))
        bad = [c for _, c in results if not c.passed]
        checks.append(Check("Candidate plans", f"{name}: every scenario plan passes the independent checks ({len(results)} checks)", not bad, f"{len(bad)} failed"))

    rows = []
    for name, p in pool.items():
        prof = cr.profile(p, scenarios, alpha, alpha_r)
        rows.append({"name": name, **prof, "lambda_source": p.extra.get("meta", {}).get("lambda", 0.0)})
    cr.pareto(rows)
    probs = [x.probability for x in scenarios]
    ws_low = [ws.runs[x.id].report.bound if getattr(ws.runs[x.id].report, "bound", None) is not None else ws.runs[x.id].report.objective for x in scenarios]
    sp_lower = pool["SP"].lower
    outage_ids = {x.id for x in scenarios if x.outage}

    chosen, result_rows, decision_rows, tail_rows = {}, [], [], []
    for lam in lambdas:
        r = cr.choose(rows, lam)
        chosen[lam] = r
        p = pool[r["name"]]
        lb = cr.lower_bound(lam, alpha, sp_lower, ws_low, probs)
        obj = r["expected"] + lam * r["cvar"]
        m = p.extra.get("meta", {})
        runtime = (m.get("small_seconds") or 0) + (m.get("scoring_seconds") or sum(getattr(x.report, "seconds", 0) or 0 for x in p.runs.values()))
        tail = risk.tail_scenarios([x.id for x in scenarios], [r["costs"][x.id] for x in scenarios], probs, alpha)
        normal = [x for x in scenarios if not x.outage]
        cvar_no_outage = risk.cvar([r["costs"][x.id] for x in normal], [x.probability / sum(y.probability for y in normal) for x in normal], alpha)
        result_rows.append({"Lambda": lam, "Chosen plan": r["name"], "Objective (E + lambda CVaR)": obj, "Proven lower bound": lb, "Gap": (obj - lb) / obj,
                            "Expected cost": r["expected"], f"CVaR {alpha:.0%}": r["cvar"], f"CVaR {alpha_r:.0%}": r["cvar_report"], f"VaR {alpha:.0%}": r["var"],
                            "Worst scenario cost": r["worst"], "Worst scenario": r["worst_scenario"], "Worst is an outage scenario": r["worst_scenario"] in outage_ids,
                            f"CVaR {alpha:.0%} without outage scenarios": cvar_no_outage, **cr.service(p, scenarios), "Solver seconds for this plan": runtime})
        decision_rows.append({"Lambda": lam, "Chosen plan": r["name"], **cr.decisions(p, inst, res, scenarios)})
        for sid, c, share in tail:
            tail_rows.append({"Lambda": lam, "Scenario": sid, "Cost": c, "Share of the 5% tail": share, "Outage": next((f"{x.outage.plant} days {x.outage.start}-{x.outage.end}" for x in scenarios if x.id == sid and x.outage), "")})
        checks.append(Check("CVaR results", f"lambda {lam:g}: chosen objective is at or above the proven lower bound", obj >= lb - 1e-6, f"objective {obj:,.2f}, bound {lb:,.2f}"))
        ru = ru_lp_cvar([r["costs"][x.id] for x in scenarios], probs, alpha)
        checks.append(Check("CVaR results", f"lambda {lam:g}: CVaR from the Rockafellar-Uryasev LP = CVaR computed directly", abs(ru - r["cvar"]) <= 1e-4 * max(1, abs(ru)), f"LP {ru:,.4f}, direct {r['cvar']:,.4f}"))
    ordered = [chosen[l] for l in sorted(lambdas)]
    checks.append(Check("CVaR results", "as lambda rises, the chosen plan's expected cost never falls and its CVaR never rises",
                        all(a["expected"] <= b["expected"] + 1e-6 and a["cvar"] >= b["cvar"] - 1e-6 for a, b in zip(ordered, ordered[1:]))))
    checks.append(Check("CVaR results", "lambda 0 chooses the plan with the lowest expected cost (Task 7's SP or better)", chosen[min(lambdas)]["expected"] <= pool["SP"].expected + 1e-6,
                        f"{chosen[min(lambdas)]['name']}: {chosen[min(lambdas)]['expected']:,.2f}; SP {pool['SP'].expected:,.2f}"))

    csv(pd.DataFrame(result_rows), out / "cvar_results.csv")
    csv(pd.DataFrame(decision_rows), out / "decisions_by_lambda.csv")
    csv(pd.DataFrame(tail_rows), out / "tail_scenarios.csv")
    csv(pd.DataFrame([{k: v for k, v in r.items() if k != "costs"} for r in rows]), out / "candidates.csv")
    csv(pd.DataFrame([{"Plan": r["name"], "Scenario": sid, "Cost": c, "Outage scenario": sid in outage_ids} for r in rows for sid, c in r["costs"].items()]), out / "candidate_scenario_costs.csv")
    cr.frontier_chart(rows, chosen, out / "figures" / "frontier.png")
    cr.distribution_chart(chosen, outage_ids, out / "figures" / "scenario_costs_by_lambda.png")
    for row in result_rows:
        print(f"lambda {row['Lambda']:g}: {row['Chosen plan']}; E {row['Expected cost']:,.2f}; CVaR95 {row[f'CVaR {alpha:.0%}']:,.2f}; worst {row['Worst scenario cost']:,.2f} (scenario {row['Worst scenario']}); gap {row['Gap']:.2%}", flush=True)
    return finish(checks, out)


def finish(checks, out):
    frame = pd.DataFrame([{"group": c.group, "check": c.name, "passed": c.passed, "detail": c.detail} for c in checks])
    csv(frame, out / "checks_all.csv")
    failed = frame[~frame["passed"]]
    print(f"Checks: {len(frame) - len(failed)} of {len(frame)} passed", flush=True)
    for r in failed.head(20).itertuples():
        print(f"  FAIL {r.group}: {r.check} ({r.detail})")
    sys.exit(1 if len(failed) else 0)


if __name__ == "__main__":
    main()
