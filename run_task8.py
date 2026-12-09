"""Run Task 8 (CVaR) on top of Task 7's saved plans. Works on Windows and Linux.

    Set N_JOBS below to the number of solves to run at the same time, then run:
        .venv\\Scripts\\python.exe run_task8.py      (Windows)
        .venv/bin/python run_task8.py              (Linux)

Needs Task 7's plans in results/stochastic/plans (the Task 8 package ships with them).
Steps: quick check (re-checks the Task 7 plans, no CPLEX needed), then the Task 8 solve.
Output is shown live and saved to results/run_task8.log.
"""
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

# ------------------------------------------------------------------------------------------------
N_JOBS = 3  # how many solves run at the same time (parallel jobs). Each gets an equal share of the CPU cores.
# ------------------------------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent


def step(title, args):
    (ROOT / "results").mkdir(exist_ok=True)
    head = f"=== {title}: started {datetime.now():%Y-%m-%d %H:%M} ==="
    print("\n" + head, flush=True)
    start = time.time()
    with open(ROOT / "results" / "run_task8.log", "a", encoding="utf-8") as fh:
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
    if not (ROOT / "results" / "stochastic" / "plans" / "sp.json.gz").exists():
        sys.exit("Task 7's plans are missing: results/stochastic/plans/sp.json.gz must exist.")
    import os
    print(f"Running {N_JOBS} solves at a time, each with about {max(1, (os.cpu_count() or 1) // N_JOBS)} of this machine's {os.cpu_count()} logical cores", flush=True)
    if step("Quick check (Task 7 plans re-checked)", ["run_cvar.py"]) != 0:
        sys.exit("The quick check failed, so nothing was solved. Send back results/run_task8.log.")
    code = step("Task 8 CVaR run", ["run_cvar.py", "--solve", "--workers", str(int(N_JOBS))])
    print("\nAll done. Zip the results/cvar folder (and results/run_task8.log, results/solver_logs) and send it back." if code == 0
          else "\nTask 8 ended with an error. Send back results/run_task8.log.")


if __name__ == "__main__":
    main()
