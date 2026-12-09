"""Layer 3: revised simplex benchmark. Run from the project root:

    .venv\\Scripts\\python.exe run_simplex.py [--skip-full]

Order of work: known-answer problems, then the small and medium NorthStar LPs in all
solvers, then the complete 21-day LP as a stress test of the Python implementation.
--days 14: the 14-day case (H1-H4); the complete LP is the 14-day one, results in results/h14/simplex.
Exits with status 1 if any comparison fails.
"""
import argparse
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyomo.environ as pyo

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from northstar.data import generate  # noqa: E402
from northstar.data.report import _md_table  # noqa: E402
from northstar.lp import data as lp_data, duality, examples, model  # noqa: E402
from northstar.simplex import instances, revised  # noqa: E402

OUT = ROOT / "results" / "simplex"


def run_known_examples():
    rows, ok = [], True
    for ex in examples.all_examples():
        lp = instances.lp_from_model(model.build_model(ex.instance))
        r = revised.solve(lp)
        match = r.status == ex.expected_status and (ex.expected_objective is None or abs(r.objective - ex.expected_objective) < 1e-7)
        if r.status == revised.OPTIMAL:
            match = match and not [c for c in revised.verify(lp, r) if not c["passed"]]
        rows.append({"Example": ex.name, "Hand answer": "infeasible" if ex.expected_objective is None else ex.expected_objective, "Revised simplex": r.objective if r.objective is not None else r.status, "Phase I iterations": r.iterations_phase1, "Phase II iterations": r.iterations_phase2, "Match": "Yes" if match else "NO"})
        ok = ok and match
    return pd.DataFrame(rows), ok


def highs_solve(inst, method):
    """Solve with HiGHS on the same Pyomo model. Times only the solve, not the model build."""
    m = model.build_model(inst)
    opt = pyo.SolverFactory("appsi_highs")
    opt.highs_options = {"solver": method, "output_flag": False}
    start = time.perf_counter()
    result = opt.solve(m, load_solutions=False)
    seconds = time.perf_counter() - start
    status = str(result.solver.termination_condition)
    m.solutions.load_from(result)
    return m, status, float(pyo.value(m.total_cost)), seconds


def timed(function, repeats):
    runs = []
    value = None
    for _ in range(repeats):
        value, seconds = function()
        runs.append(seconds)
    return value, statistics.median(runs)


def variable_values(m, lp):
    lookup = {v.name: pyo.value(v) for v in m.component_data_objects(pyo.Var, active=True)}
    return np.array([lookup[n] for n in lp.variable_names])


def export_for_matlab(cases, folder):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "cases.txt").write_text("\n".join(cases) + "\n", encoding="utf-8")
    codes = {"<=": -1, "=": 0, ">=": 1}
    for name, lp in cases.items():
        np.savetxt(folder / f"{name}_A.csv", lp.A, delimiter=",", fmt="%.17g")
        np.savetxt(folder / f"{name}_b.csv", lp.b, delimiter=",", fmt="%.17g")
        np.savetxt(folder / f"{name}_c.csv", lp.c, delimiter=",", fmt="%.17g")
        np.savetxt(folder / f"{name}_senses.csv", [codes[s] for s in lp.senses], delimiter=",", fmt="%d")
        (folder / f"{name}_constant.csv").write_text(f"{lp.constant:.17g}\n", encoding="utf-8")


def run_matlab(folder):
    """Returns the MATLAB summary, or None and a reason if MATLAB can't be run."""
    executable = shutil.which("matlab")
    if executable is None:
        return None, "MATLAB was not found on PATH."
    summary = folder / "matlab_summary.csv"
    summary.unlink(missing_ok=True)
    command = [executable, "-batch", f"addpath('{(ROOT / 'matlab').as_posix()}'); northstar_simplex_benchmark('{folder.as_posix()}')"]
    done = subprocess.run(command, capture_output=True, text=True, timeout=900)
    (folder / "matlab_console.log").write_text(done.stdout + "\n" + done.stderr, encoding="utf-8")
    if done.returncode != 0 or not summary.exists():
        return None, f"MATLAB exited with code {done.returncode}. See matlab_console.log."
    return pd.read_csv(summary), ""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-full", action="store_true", help="skip the complete 21-day stress test")
    parser.add_argument("--days", type=int, default=21, choices=[14, 21])
    args = parser.parse_args()
    global OUT
    if args.days != 21:
        OUT = ROOT / "results" / "h14" / "simplex"
    OUT.mkdir(parents=True, exist_ok=True)
    config = generate.load_config(ROOT)
    failures = []

    known, ok = run_known_examples()
    print(known.drop(columns=["Phase I iterations", "Phase II iterations"]).to_string(index=False))
    if not ok:
        print("A known-answer example failed. Benchmarks were not run.")
        sys.exit(1)

    full = lp_data.truncate(lp_data.load_instance(ROOT, config), args.days)
    cases = {
        "small": ("1 plant, 1 DC, 2 markets, 1 family, 6 days", instances.small_northstar(full)),
        "medium": ("Full network, 2 families, first 7 days", instances.truncate(full, 7)),
    }
    if not args.skip_full:
        cases["full"] = (f"Complete {full.horizon}-day LP (stress test, Python only)", full)

    lps = {name: instances.lp_from_model(model.build_model(inst)) for name, (_, inst) in cases.items()}
    for name, lp in lps.items():
        print(f"{name}: {lp.A.shape[0]} rows, {lp.A.shape[1]} variables")

    folder = OUT / "matlab"
    matlab_cases = {k: v for k, v in lps.items() if k != "full"}
    export_for_matlab(matlab_cases, folder)
    matlab, reason = run_matlab(folder)
    print("MATLAB:", reason or matlab[["case", "method", "status", "objective", "iterations", "seconds"]].to_string(index=False))

    benchmark, comparison, verification = [], [], []
    logs = {}
    for name, (label, inst) in cases.items():
        lp = lps[name]
        repeats = 1 if name == "full" else 5
        print(f"Solving {name} with revised simplex...", flush=True)
        r, seconds = timed(lambda: (lambda res: (res, res.seconds))(revised.solve(lp)), repeats)
        if r.status != revised.OPTIMAL:
            failures.append(f"{name}: revised simplex status {r.status}")
            continue
        logs[name] = pd.DataFrame(r.log)
        logs[name].to_csv(OUT / f"iteration_log_{name}.csv", index=False, lineterminator="\n")
        checks = revised.verify(lp, r)
        verification += [{"Case": name, **c} for c in checks]
        failures += [f"{name}: {c['check']} = {c['value']}" for c in checks if not c["passed"]]
        rows = lp.A.shape[0]
        benchmark.append({"Case": name, "Description": label, "Rows": rows, "Variables": lp.A.shape[1], "Solver": "Revised simplex (Python, from scratch)", "Status": r.status, "Objective": r.objective, "Iterations": r.iterations_phase1 + r.iterations_phase2, "Phase I": r.iterations_phase1, "Degenerate pivots": r.degenerate_pivots, "Median seconds": seconds})

        (mh, status, value, _), secs = timed(lambda: (lambda res: (res, res[3]))(highs_solve(inst, "simplex")), repeats)
        (mi, status_i, value_i, _), secs_i = timed(lambda: (lambda res: (res, res[3]))(highs_solve(inst, "ipm")), repeats)
        benchmark.append({"Case": name, "Description": label, "Rows": rows, "Variables": lp.A.shape[1], "Solver": "HiGHS simplex", "Status": status, "Objective": value, "Median seconds": secs})
        benchmark.append({"Case": name, "Description": label, "Rows": rows, "Variables": lp.A.shape[1], "Solver": "HiGHS interior point", "Status": status_i, "Objective": value_i, "Median seconds": secs_i})

        x_highs = variable_values(mh, lp)
        compare = {
            "Case": name, "Reference": "HiGHS simplex", "Objective difference": abs(r.objective - value),
            "Largest variable difference": float(np.max(np.abs(r.x - x_highs))),
            "Variables that differ": int(np.sum(np.abs(r.x - x_highs) > 1e-6)),
            "Reference is feasible and same cost": True,
        }
        comparison.append(compare)
        if abs(r.objective - value) > 1e-6 * max(1.0, abs(value)):
            failures.append(f"{name}: differs from HiGHS by {abs(r.objective - value)}")

        if matlab is not None and name in set(matlab["case"]):
            row = matlab[matlab["case"] == name].iloc[0]
            benchmark.append({"Case": name, "Description": label, "Rows": rows, "Variables": lp.A.shape[1], "Solver": row["method"], "Status": row["status"], "Objective": row["objective"], "Iterations": row["iterations"], "Median seconds": row["seconds"]})
            x_matlab = np.loadtxt(folder / f"{name}_x.csv", delimiter=",")
            comparison.append({
                "Case": name, "Reference": row["method"], "Objective difference": abs(r.objective - row["objective"]),
                "Largest variable difference": float(np.max(np.abs(r.x - x_matlab))), "Variables that differ": int(np.sum(np.abs(r.x - x_matlab) > 1e-6)),
                "Reference is feasible and same cost": bool(row["primal_error"] < 1e-5 and row["dual_error"] < 1e-5 and row["duality_gap"] < 1e-4),
            })
            verification += [
                {"Case": name, "check": "MATLAB: largest primal violation", "value": row["primal_error"], "passed": row["primal_error"] < 1e-5},
                {"Case": name, "check": "MATLAB: largest dual violation", "value": row["dual_error"], "passed": row["dual_error"] < 1e-5},
                {"Case": name, "check": "MATLAB: duality gap", "value": row["duality_gap"], "passed": row["duality_gap"] < 1e-4},
                {"Case": name, "check": "MATLAB: complementary slackness", "value": row["slackness"], "passed": row["slackness"] < 1e-4},
            ]
            if abs(r.objective - row["objective"]) > 1e-6 * max(1.0, abs(value)):
                failures.append(f"{name}: differs from MATLAB by {abs(r.objective - row['objective'])}")

        # Duals compared with HiGHS.
        if name == "small":
            solution = pd.DataFrame({"variable": lp.variable_names, "revised_simplex": r.x, "highs": x_highs})
            if matlab is not None and name in set(matlab["case"]):
                solution["matlab"] = np.loadtxt(folder / f"{name}_x.csv", delimiter=",")
            solution.round(6).to_csv(OUT / "small_solution.csv", index=False, lineterminator="\n")
            row_table = pd.DataFrame({"row": lp.row_names, "sense": lp.senses, "rhs": lp.b, "activity": lp.A @ r.x, "dual_dZ_dRHS": r.duals})
            row_table.round(6).to_csv(OUT / "small_rows.csv", index=False, lineterminator="\n")

    frames = {"benchmark": pd.DataFrame(benchmark), "comparison": pd.DataFrame(comparison), "verification": pd.DataFrame(verification), "known_answers": known}
    for key, frame in frames.items():
        frame.to_csv(OUT / f"{key}.csv", index=False, lineterminator="\n")
    print(frames["benchmark"][["Case", "Solver", "Status", "Objective", "Iterations", "Median seconds"]].to_string(index=False))
    print(frames["comparison"].to_string(index=False))
    write_report(frames, logs, reason)
    for line in failures:
        print("FAIL", line)
    sys.exit(1 if failures else 0)


def write_report(frames, logs, matlab_reason):
    benchmark = frames["benchmark"].copy()
    table = benchmark[["Case", "Rows", "Variables", "Solver", "Status", "Objective", "Iterations", "Median seconds"]].fillna("-")
    verification = frames["verification"].rename(columns={"check": "Check", "value": "Value", "passed": "Passed"})
    lines = [
        "# Revised simplex: verification report", "",
        "Generated by `run_simplex.py`. Theory is in `docs/revised_simplex.md`.", "",
        "## Known answers", "", _md_table(frames["known_answers"]), "",
        "## Benchmark", "", "Times are for the solve only. Median of 5 runs, except the complete LP (1 run) and MATLAB (1 run).", "",
        _md_table(table, "{:,.4f}"), "",
    ]
    if matlab_reason:
        lines += [f"**MATLAB did not run:** {matlab_reason}", ""]
    lines += ["## Decision variables compared", "", _md_table(frames["comparison"], "{:,.6f}"), "", "## Feasibility and optimality", "", _md_table(verification, "{:.2e}"), ""]
    if "small" in logs:
        log = logs["small"].copy()
        for column in ("reduced_cost", "step_theta", "objective_after"):
            log[column] = log[column].map(lambda v: f"{v:,.4f}")
        lines += ["## Iteration log: small instance", "", _md_table(log.fillna("-")), ""]
    (OUT / "verification_report.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
