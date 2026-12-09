"""Run every test in the project, from Task 1 onward, and log all of it.

    .venv\\Scripts\\python.exe run_all_tests.py            run and log
    .venv\\Scripts\\python.exe run_all_tests.py --commit   also commit the results to git

Each run writes to results/test_logs/run_<date>_<time>/:
    test_log.md          readable log: conditions, expected, obtained, result, interpretation
    test_log.csv         the same, for filtering
    summary.csv          counts by stage
    environment.json     software versions, checksums, seeds and git commit
    console/             the full screen output of every step
results/test_logs/history.csv and history.md gain one row per run.
results/test_logs/latest/ holds a copy of the newest run.

Exits with status 1 if anything fails.
"""
import argparse
import hashlib
import json
import platform
import shutil
import subprocess
import sys
import time
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from northstar import testlog  # noqa: E402
from northstar.data import generate, m5  # noqa: E402

PY = sys.executable
STEPS = [
    ("01_data_pipeline", "Generate and validate the 13 tables", [PY, "run_data_pipeline.py", "all"], "T1"),
    ("02_forecast_trend", "Forecast trend test", [PY, "experiments/forecast_trend_backtest.py"], "T1"),
    ("03_lp", "Hand examples and LP cases", [PY, "run_lp.py"], "T2"),
    ("04_route_ties", "Route test", [PY, "experiments/lp_route_ties.py"], "T2"),
    ("05_duality", "Duality and sensitivity", [PY, "run_duality.py"], "T3"),
    ("06_simplex", "Revised simplex benchmark, including MATLAB and the complete LP", [PY, "run_simplex.py"], "T4"),
    ("06b_fill_rate_diagnostic", "Fill-rate diagnostic", [PY, "experiments/fill_rate_diagnostic.py"], "FR"),
    ("06c_milp", "Layer 4 lot-sizing MILP", [PY, "run_milp.py"], "T5"),
    ("06d_baseline", "Week 5 siloed baseline", [PY, "run_baseline.py"], "W5"),
    ("06f_late_delivery", "Additional Task 1: late delivery and churn (Layer 5 plan re-checked; solve with run_late_delivery.py --solve)", [PY, "run_late_delivery.py"], "AT1"),
    ("06g_stochastic", "Task 7 stochastic: scenarios, hand examples, feasibility; re-check saved plans (solve with run_stochastic.py --solve)", [PY, "run_stochastic.py"], "T7"),
    ("06h_cvar", "Task 8 CVaR: hand example and CVaR checks; re-check saved plans (solve with run_cvar.py --solve)", [PY, "run_cvar.py"], "T8"),
    ("06i_rolling", "Task 9 rolling horizon: experiment and baseline checks; re-check saved results (solve with run_rolling.py --solve)", [PY, "run_rolling.py"], "T9"),
    ("06j_dp", "Task 10 dynamic programming: DP vs MILP, (s, S) structure, stochastic comparison", [PY, "run_dp.py"], "T10"),
    ("06k_h14", "14-day case, every task: Tasks 1-6, Additional Task 1 and Task 10 rerun locally; Tasks 7-9 re-check the saved CPLEX results", [PY, "run_h14.py"], "H14"),
    ("06e_integrated", "Task 6 integrated MILP: re-check saved plans (solve with run_integrated.py --solve)", [PY, "run_integrated.py"], "T6"),
    ("07_excel_build", "Build the assumptions document and workbook", [PY, "run_excel.py"], "EX"),
    ("08_excel_verify", "Test the workbook in real Excel", ["powershell", "-ExecutionPolicy", "Bypass", "-File", "tools/verify_excel.ps1"], "EX"),
]


def git(*args):
    done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else "unavailable"


def tree_hash(folder):
    digest = hashlib.sha256()
    for path in sorted(Path(folder).rglob("*.csv")):
        digest.update(path.relative_to(folder).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def tool_version(command):
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=60)
        return (done.stdout or done.stderr).strip().splitlines()[0]
    except Exception as error:  # the tool simply isn't available
        return f"unavailable ({type(error).__name__})"


def environment(config, run_id, started):
    packages = {name: version(name) for name in ("numpy", "pandas", "matplotlib", "pyomo", "highspy", "openpyxl")}
    matlab = sorted((Path("C:/Program Files/MATLAB")).glob("R*")) if Path("C:/Program Files/MATLAB").exists() else []
    return {
        "Run ID": run_id,
        "Started": started,
        "Git commit tested": git("rev-parse", "--short", "HEAD"),
        "Uncommitted files when the run started": len([l for l in git("status", "--short").splitlines() if l.strip()]),
        "Operating system": platform.platform(),
        "Processor": platform.processor(),
        "Python": sys.version.split()[0],
        **{f"Package {k}": v for k, v in packages.items()},
        "MATLAB": matlab[-1].name if matlab else "not found",
        "MATLAB Optimization Toolbox": "not installed: a separate MATLAB simplex is used instead of linprog",
        "Excel": "Real Excel through COM automation",
        "Seed": config["seed"],
        "M5 archive MD5 (required)": config["m5_sha_md5"],
        "M5 archive MD5 (found)": m5.file_md5(ROOT / config["paths"]["m5_zip"]),
        "Config SHA-256": hashlib.sha256((ROOT / "config" / "data_config.json").read_bytes()).hexdigest(),
        "Base capacity factor C": config["lp"]["tightness_c"],
        "LP options": json.dumps(config["lp"]["base_options"]),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--commit", action="store_true", help="commit the results to git after the run")
    args = parser.parse_args()

    config = generate.load_config(ROOT)
    now = datetime.now()
    run_id = now.strftime("%Y-%m-%d_%H%M%S")
    logs = ROOT / "results" / "test_logs"
    folder = logs / f"run_{run_id}"
    console = folder / "console"
    console.mkdir(parents=True)
    env = environment(config, run_id, now.isoformat(timespec="seconds"))

    log = testlog.Log()
    data_before = {name: tree_hash(ROOT / config["paths"][name]) for name in ("final_dir", "sensitivity_dir")}
    for name, label, command, stage in STEPS:
        start = time.perf_counter()
        done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
        seconds = time.perf_counter() - start
        (console / f"{name}.log").write_text(f"COMMAND: {' '.join(command)}\nEXIT CODE: {done.returncode}\nSECONDS: {seconds:.1f}\n\n{done.stdout}\n{done.stderr}", encoding="utf-8", newline="\n")
        log.add("RUN", "Steps", label, " ".join(Path(c).name if c == PY else c for c in command), "Exit code 0", f"Exit code {done.returncode}; {seconds:.1f} s", testlog.passfail(done.returncode == 0), "This step ran to completion." if done.returncode == 0 else "This step failed. See its console log.", f"console/{name}.log")
        print(f"{name}: exit {done.returncode}, {seconds:.1f} s", flush=True)

    unit_json = console / "unit_tests.json"
    start = time.perf_counter()
    done = subprocess.run([PY, "tools/run_unit_tests.py", str(unit_json)], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    (console / "09_unit_tests.log").write_text(f"EXIT CODE: {done.returncode}\n\n{done.stdout}\n{done.stderr}", encoding="utf-8", newline="\n")
    log.add("RUN", "Steps", "All unit tests", "tools/run_unit_tests.py", "Exit code 0", f"Exit code {done.returncode}; {time.perf_counter() - start:.1f} s", testlog.passfail(done.returncode == 0), "All unit tests ran." if done.returncode == 0 else "A unit test failed. See its record.", "console/09_unit_tests.log")
    print(f"09_unit_tests: exit {done.returncode}", flush=True)

    # Regenerating the data must change nothing.
    for name, label in (("final_dir", "data/final"), ("sensitivity_dir", "data/sensitivity")):
        after = tree_hash(ROOT / config["paths"][name])
        log.add("RUN", "Reproducibility", f"Regenerating {label} changes nothing", "All CSV files hashed before and after a full regeneration from M5, with the same seed.", data_before[name], after, testlog.passfail(after == data_before[name]), "The data is exactly reproducible from the raw archive and seed.", label)

    objective = testlog.collect(ROOT, config, ROOT / config["paths"]["m5_zip"], log)
    if unit_json.exists():
        testlog.add_unit_tests(ROOT, log, unit_json)

    history = logs / "history.csv"
    previous = pd.read_csv(history).iloc[-1] if history.exists() else None
    if previous is None:
        log.add("RUN", "Comparison with the previous run", "Base LP objective unchanged", "First logged run, so there's nothing earlier to compare.", "No earlier value", f"{objective:,.4f}", "RECORDED", "Later runs will compare against this one.", "history.csv")
    elif config["lp"].get("rebaseline") and abs(previous["base_lp_objective"] - config["lp"]["rebaseline"]["from_objective"]) < 1e-3 and abs(objective - previous["base_lp_objective"]) >= 1e-4:
        reason = config["lp"]["rebaseline"]["reason"]
        log.add("RUN", "Comparison with the previous run", "Base LP objective changed for a logged reason", f"Previous run {previous['run_id']}, at commit {previous['git_commit']}. Logged reason: {reason}", f"Change from {config['lp']['rebaseline']['from_objective']:,.4f}, as logged in config lp.rebaseline", f"{previous['base_lp_objective']:,.4f} to {objective:,.4f}", "PASS", "An intended re-baseline, recorded with its reason. Remove lp.rebaseline after this run, so later runs compare normally.", "config/data_config.json")
    else:
        log.add("RUN", "Comparison with the previous run", "Base LP objective unchanged", f"Previous run {previous['run_id']}, at commit {previous['git_commit']}.", f"{previous['base_lp_objective']:,.4f}", f"{objective:,.4f}", testlog.passfail(abs(objective - previous["base_lp_objective"]) < 1e-4), "Any change here should have a logged reason.", "history.csv")

    failed = testlog.write_run(folder, run_id, log.records, env)
    summary = testlog.summarize(log.records)
    bench = pd.read_csv(ROOT / "results" / "simplex" / "benchmark.csv")
    row = {
        "run_id": run_id, "git_commit": env["Git commit tested"], "uncommitted_at_start": env["Uncommitted files when the run started"],
        "pass": int(summary["PASS"].sum()), "fail": failed, "recorded": int(summary["RECORDED"].sum()), "not_run": int(summary["NOT RUN"].sum()),
        "base_lp_objective": round(objective, 4),
        "simplex_full_objective": round(float(bench[(bench["Case"] == "full") & bench["Solver"].str.startswith("Revised")]["Objective"].iloc[0]), 4),
        "simplex_full_seconds": round(float(bench[(bench["Case"] == "full") & bench["Solver"].str.startswith("Revised")]["Median seconds"].iloc[0]), 2),
        "matlab_small_objective": round(float(bench[(bench["Case"] == "small") & bench["Solver"].str.startswith("MATLAB")]["Objective"].iloc[0]), 4),
    }
    testlog.append_history(history, row)
    latest = logs / "latest"
    if latest.exists():
        shutil.rmtree(latest)
    shutil.copytree(folder, latest)

    print(summary.to_string(index=False))
    print(f"Log: {folder / 'test_log.md'}")
    print("ALL CHECKS PASSED" if failed == 0 else f"{failed} CHECKS FAILED")

    if args.commit:
        git("add", "-A")
        message = (f"Test run {run_id}: {row['pass']} passed, {row['fail']} failed\n\n"
                   f"{row['recorded']} measurements recorded, {row['not_run']} not run.\nBase LP objective {objective:,.4f} CU.\n\n"
                   "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\n")
        done = subprocess.run(["git", "commit", "-q", "-m", message], cwd=ROOT, capture_output=True, text=True)
        print("Committed:", git("rev-parse", "--short", "HEAD") if done.returncode == 0 else done.stderr)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
