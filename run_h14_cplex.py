"""The 14-day case on CPLEX: Task 7 (stochastic), then Task 8 (CVaR), then Task 9 (rolling horizon), in one go.

    Set WORKERS below, then run:
        .venv\\Scripts\\python.exe run_h14_cplex.py      (Windows)
        .venv/bin/python run_h14_cplex.py              (Linux, inside tmux)

Same models and rules as the 21-day runs, on days 1-14 (defaults H1-H7 in docs/decisions.md). Steps:
    1. Quick checks for all three (no CPLEX needed). Nothing is solved if one fails.
    2. Task 7 full run  -> results/h14/stochastic   (log results/run_h14_task7.log)
    3. Task 8 full run  -> results/h14/cvar         (needs Task 7's plans; log results/run_h14_task8.log)
    4. Task 9 full run  -> results/h14/rolling      (independent of 7-8; log results/run_h14_task9.log)
A step that fails is reported and the later independent steps still run.
"""
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

# ------------------------------------------------------------------------------------------------
WORKERS = 3  # solves run at the same time (as in the Task 8 and Task 9 runs); each gets cores / WORKERS threads
# ------------------------------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent
LOGS = ROOT / "results"
DAYS = ["--days", "14"]


def step(title, args, log):
    """Run one script, showing its output live and saving it to a log. Returns its exit code."""
    LOGS.mkdir(exist_ok=True)
    head = f"=== {title}: started {datetime.now():%Y-%m-%d %H:%M} ==="
    print("\n" + head, flush=True)
    start = time.time()
    with open(LOGS / log, "a", encoding="utf-8") as fh:
        fh.write("\n" + head + "\n")
        proc = subprocess.Popen([sys.executable, "-u", *args], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        for line in proc.stdout:
            print(line, end="", flush=True)
            fh.write(line)
            fh.flush()
        code = proc.wait()
        tail = f"=== {title}: finished {datetime.now():%Y-%m-%d %H:%M} after {(time.time() - start) / 3600:.2f} h, exit code {code} ==="
        fh.write(tail + "\n")
    print(tail, flush=True)
    return code


def main():
    w = ["--workers", str(int(WORKERS))]
    print(f"14-day case on CPLEX: {WORKERS} solves at a time, each with about {max(1, (os.cpu_count() or 1) // WORKERS)} of {os.cpu_count()} logical cores", flush=True)
    quick = [("Quick check, Task 7", ["run_stochastic.py", *DAYS]), ("Quick check, Task 8", ["run_cvar.py", *DAYS]), ("Quick check, Task 9", ["run_rolling.py", *DAYS])]
    if any(step(t, a, "run_h14_quick_check.log") != 0 for t, a in quick):
        sys.exit("A quick check failed, so nothing was solved. Send back results/run_h14_quick_check.log.")
    codes = {}
    codes["Task 7"] = step("Task 7 full run (14 days)", ["run_stochastic.py", *DAYS, "--solve", *w], "run_h14_task7.log")
    if (ROOT / "results" / "h14" / "stochastic" / "plans" / "sp.json.gz").exists():
        codes["Task 8"] = step("Task 8 full run (14 days)", ["run_cvar.py", *DAYS, "--solve", *w], "run_h14_task8.log")
    else:
        print("Task 7 saved no SP plan, so Task 8 was skipped.", flush=True)
        codes["Task 8"] = "skipped"
    codes["Task 9"] = step("Task 9 full run (14 days)", ["run_rolling.py", *DAYS, "--solve", *w], "run_h14_task9.log")
    print("\nSummary: " + "; ".join(f"{k}: {'ok' if v == 0 else v if isinstance(v, str) else f'exit code {v}'}" for k, v in codes.items()), flush=True)
    print("Zip and send back: results/h14 (stochastic, cvar, rolling), results/run_h14_*.log and results/solver_logs.", flush=True)


if __name__ == "__main__":
    main()
