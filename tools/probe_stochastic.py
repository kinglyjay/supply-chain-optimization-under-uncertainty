"""Task 7 timing probe: how hard is the two-stage model (owner's design S1-S4) for a given solver?

Run from the project folder:
    .venv\\Scripts\\python.exe tools\\probe_stochastic.py --engine cplex
    .venv\\Scripts\\python.exe tools\\probe_stochastic.py --engine gurobi
    .venv\\Scripts\\python.exe tools\\probe_stochastic.py --engine highs --sizes 1,5

Size 1 is the expected-value (EV) problem: one scenario with mean demand and expected plant hours.
Sizes above 1 are the stochastic program over the first n scenarios (probabilities rescaled).
Results are appended to results/stochastic/probe.csv with the machine's details, so runs on different
machines can be compared. This is a probe only: it doesn't produce Task 7 results.
"""
import argparse
import csv
import os
import platform
import sys
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from northstar.data import generate  # noqa: E402
from northstar.integrated import data as int_data  # noqa: E402
from northstar.lp import data as lp_data  # noqa: E402
from northstar.milp import data as milp_data  # noqa: E402
from northstar.milp import solver  # noqa: E402
from northstar.stochastic import model as sm  # noqa: E402
from northstar.stochastic import scenarios as sc  # noqa: E402


def machine():
    ram = None
    try:
        import psutil

        ram = round(psutil.virtual_memory().total / 2**30, 1)
    except ImportError:
        pass
    return {"machine": platform.node(), "cpu": platform.processor(), "cores": os.cpu_count(), "ram_gb": ram}


def check_gurobi():
    try:
        import gurobipy as gp
    except ImportError:
        sys.exit("gurobipy isn't installed: run  .venv\\Scripts\\python.exe -m pip install gurobipy")
    try:
        m = gp.Model(env=gp.Env())
        m.addVars(2500)
        m.update()
        m.Params.OutputFlag = 0
        m.optimize()
    except gp.GurobiError as e:
        sys.exit(f"Gurobi has no full licence on this machine ({e}). Put gurobi.lic in your home folder, then run this again.")
    print(f"Gurobi {'.'.join(map(str, gp.gurobi.version()))}: full licence found", flush=True)


def check_cplex():
    """CPLEX must be the full (academic) edition, and must agree with HiGHS on a small test model."""
    import pyomo.environ as pyo

    def small(n):
        m = pyo.ConcreteModel()
        m.x = pyo.Var(range(n), domain=pyo.NonNegativeIntegers, bounds=(0, 10))
        m.y = pyo.Var(range(n), domain=pyo.NonNegativeReals)
        m.c = pyo.ConstraintList()
        for i in range(n):
            m.c.add(m.y[i] <= 7.3 * m.x[i])
        m.c.add(sum(m.y[i] for i in range(n)) >= 41.15 * n)
        m.total_cost = pyo.Objective(expr=sum((5 + i % 7) * m.x[i] + 0.3 * m.y[i] for i in range(n)))
        return m

    try:
        c = solver.solve(small(30), 60, 1e-9, threads=2, engine="cplex")
    except RuntimeError as e:
        sys.exit(str(e))
    h = solver.solve(small(30), 60, 1e-9, threads=2, engine="highs")
    if not (c.is_optimal and abs(c.objective - h.objective) <= 1e-6 * abs(h.objective)):
        sys.exit(f"CPLEX self-check failed: CPLEX {c.status} {c.objective}, HiGHS {h.status} {h.objective}. Send me this line.")
    print(f"CPLEX self-check passed: {c.objective:.4f} = HiGHS {h.objective:.4f}, bound {c.bound}, nodes {c.nodes}", flush=True)
    try:
        big = solver.solve(small(1500), 120, 1e-3, threads=2, engine="cplex")  # 3,000 variables: above the free edition's 1,000
    except Exception as e:  # the free edition stops with a size-limit error
        sys.exit(f"CPLEX looks like the size-limited free edition ({e}). Install the academic CPLEX Optimization Studio.")
    if not big.has_solution:
        sys.exit(f"CPLEX found no solution to a 3,000-variable test ({big.status}): probably the size-limited free edition. Install the academic edition.")
    print("CPLEX full edition confirmed (3,000-variable test solved)", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", choices=["highs", "gurobi", "cplex"], default="cplex")
    ap.add_argument("--sizes", default="1,5,30", help="comma-separated: 1 = EV problem, n > 1 = stochastic program on n scenarios")
    ap.add_argument("--nodes", type=int, default=None, help="node limit per solve (default: none)")
    ap.add_argument("--minutes", type=float, default=30, help="time limit per solve")
    ap.add_argument("--gap", type=float, default=1e-3)
    ap.add_argument("--threads", type=int, default=None, help="default: all cores")
    args = ap.parse_args()
    if args.engine == "gurobi":
        check_gurobi()
    if args.engine == "cplex":
        check_cplex()

    config = generate.load_config(ROOT)
    inst = lp_data.with_late_delivery(lp_data.load_instance(ROOT, config, options=replace(lp_data.base_options(config), trip_cost_share=False)), config)
    setup = milp_data.load_setup_data(ROOT, config)
    res = int_data.load_resources(ROOT, config, inst)
    settings = {"shift_tiebreak": config["integrated"]["shift_tiebreak"], "fill_penalty_price_multiple": 1.0}
    threads = args.threads or os.cpu_count()
    info = machine()
    print(f"Machine: {info}", flush=True)

    out = ROOT / "results" / "stochastic" / "probe.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    new = not out.exists()
    for n in [int(s) for s in args.sizes.split(",")]:
        t0 = time.perf_counter()
        if n == 1:
            scen = sc.load_scenarios(ROOT, config)
            demand, frac = sc.mean_scenario(scen, inst.plants, inst.periods)
            m = sm.build_scenario(replace(inst, demand=demand), setup, res, frac, settings)
            label = "EV problem"
        else:
            scen = sc.load_scenarios(ROOT, config, count=None if n == 30 else n)
            blocks = {s.id: sm.build_scenario(sc.scenario_instance(inst, s), setup, res, s.capacity_fraction(inst.plants, inst.periods), settings, stage1_integer=False) for s in scen}
            m = sm.build_sp(blocks, {s.id: s.probability for s in scen})
            label = f"stochastic program, {n} scenarios"
        built = time.perf_counter() - t0
        r = solver.solve(m, args.minutes * 60, args.gap, threads=threads, max_nodes=args.nodes, engine=args.engine)
        row = {"when": datetime.now().isoformat(timespec="seconds"), "engine": args.engine, "problem": label, "scenarios": n, "variables": m.nvariables(), "constraints": m.nconstraints(),
               "status": r.status, "objective": r.objective, "bound": r.bound, "gap": r.gap, "nodes": r.nodes, "solve_seconds": round(r.seconds, 1), "build_seconds": round(built, 1),
               "threads": threads, "node_limit": args.nodes, "time_limit_minutes": args.minutes, **info}
        print(f"{label}: {r.status}, objective {r.objective}, bound {r.bound}, gap {r.gap if r.gap is None else f'{r.gap:.2%}'}, {r.seconds:.0f} s", flush=True)
        with out.open("a", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(row))
            if new:
                w.writeheader()
                new = False
            w.writerow(row)
    print(f"Saved to {out}")


if __name__ == "__main__":
    main()
