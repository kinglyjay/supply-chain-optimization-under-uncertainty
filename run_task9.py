"""Run Task 9 (rolling horizon, one-shot plan, siloed rules, 5 experiments, scalability sweep). Windows and Linux.

    Set N_JOBS below, then run:
        .venv\\Scripts\\python.exe run_task9.py      (Windows)
        .venv/bin/python run_task9.py              (Linux)
    Add --days 14 for the 14-day case (results in results/h14/rolling, log results/run_task9_h14.log).

Steps: a quick check (no CPLEX needed), then the full run. Output is shown live and saved to results/run_task9.log.
"""
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

# ------------------------------------------------------------------------------------------------
N_JOBS = 3  # how many experiments run at the same time; each solve gets cores / N_JOBS threads
# ------------------------------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent
DAYS = ["--days", "14"] if "--days" in sys.argv and sys.argv[sys.argv.index("--days") + 1] == "14" else []
LOG = ROOT / "results" / ("run_task9_h14.log" if DAYS else "run_task9.log")


def step(title, args):
    (ROOT / "results").mkdir(exist_ok=True)
    head = f"=== {title}: started {datetime.now():%Y-%m-%d %H:%M} ==="
    print("\n" + head, flush=True)
    start = time.time()
    with open(LOG, "a", encoding="utf-8") as fh:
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
    print(f"Running {N_JOBS} experiments at a time, each solve with about {max(1, (os.cpu_count() or 1) // N_JOBS)} of {os.cpu_count()} logical cores", flush=True)
    folder = "results/h14/rolling" if DAYS else "results/rolling"
    log = LOG.relative_to(ROOT).as_posix()
    print(f"Planning horizon: {14 if DAYS else 21} days", flush=True)
    if step("Quick check", ["run_rolling.py", *DAYS]) != 0:
        sys.exit(f"The quick check failed, so nothing was solved. Send back {log}.")
    code = step("Task 9 run", ["run_rolling.py", *DAYS, "--solve", "--workers", str(int(N_JOBS))])
    print(f"\nAll done. Zip the {folder} folder (and {log}, results/solver_logs) and send it back." if code == 0
          else f"\nTask 9 ended with an error. Send back {log}.")


if __name__ == "__main__":
    main()
