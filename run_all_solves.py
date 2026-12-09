"""Run Task 7's full run, then Task 8's, in one go. Built for the Ubuntu server; works on Windows too.

    Set N_JOBS below to the number of CPU cores to use, then run:
        .venv/bin/python run_all_solves.py          (Linux)
        .venv\\Scripts\\python.exe run_all_solves.py   (Windows)

N_JOBS caps the cores used: single big solves use all N_JOBS, side-by-side solves get 4 cores each, and the
group problems share them. Each step's printed output is also saved in results/run_*.log.
"""
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

# ------------------------------------------------------------------------------------------------
N_JOBS = 30  # number of CPU cores to use (e.g. 20 or 30). None = the config's settings (tuned for 32).
# ------------------------------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent
LOGS = ROOT / "results"


def step(title, args, log):
    """Run one script, showing its output live and saving it to a log. Returns its exit code."""
    LOGS.mkdir(exist_ok=True)
    print(f"\n=== {title}: started {datetime.now():%Y-%m-%d %H:%M} ===", flush=True)
    start = time.time()
    with open(LOGS / log, "a", encoding="utf-8") as fh:
        fh.write(f"\n=== {title}: started {datetime.now():%Y-%m-%d %H:%M} ===\n")
        proc = subprocess.Popen([sys.executable, "-u", *args], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        for line in proc.stdout:
            print(line, end="", flush=True)
            fh.write(line)
            fh.flush()
        code = proc.wait()
        msg = f"=== {title}: finished {datetime.now():%Y-%m-%d %H:%M} after {(time.time() - start) / 3600:.2f} h, exit code {code} ===\n"
        fh.write(msg)
    print(msg, flush=True)
    return code


def main():
    cores = [] if N_JOBS is None else ["--cores", str(int(N_JOBS))]
    print(f"Using {'the config settings' if N_JOBS is None else f'at most {N_JOBS} cores'}", flush=True)

    if step("Quick check, Task 7", ["run_stochastic.py"], "run_quick_check.log") != 0 or step("Quick check, Task 8", ["run_cvar.py"], "run_quick_check.log") != 0:
        print("The quick checks failed, so nothing was solved. Send back results/run_quick_check.log.")
        sys.exit(1)

    step("Task 7 full run", ["run_stochastic.py", "--solve", *cores], "run_task7.log")
    if not (ROOT / "results" / "stochastic" / "plans" / "sp.json.gz").exists():
        print("Task 7 saved no plan, so Task 8 can't run. Send back the results folder.")
        sys.exit(1)

    step("Task 8 full run", ["run_cvar.py", "--solve", *cores], "run_task8.log")
    print("\nAll done. Zip the whole results folder and send it back.")


if __name__ == "__main__":
    main()
