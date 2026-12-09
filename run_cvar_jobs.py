"""Task 8 (CVaR) run with its settings in the script: no command-line options needed.

    Edit the settings below, then run:
        .venv\\Scripts\\python.exe run_cvar_jobs.py      (Windows)
        .venv/bin/python run_cvar_jobs.py              (Linux)

It does exactly what  run_cvar.py --solve --workers N_JOBS  does (the same code underneath), so results
are identical. Needs Task 7's plans in results/stochastic/plans.
"""
import sys

# ------------------------------------------------------------------------------------------------
N_JOBS = 3     # how many solves run at the same time (parallel jobs); each gets cores / N_JOBS threads
SOLVE = True   # True: solve Task 8 (needs CPLEX). False: only re-check saved plans and redo the analysis
# ------------------------------------------------------------------------------------------------

import run_cvar  # noqa: E402  (the Task 8 program; imported after the settings so they're the first thing you see)

if __name__ == "__main__":
    if int(N_JOBS) < 1:
        sys.exit("N_JOBS must be 1 or more")
    sys.argv = ["run_cvar.py", *(["--solve"] if SOLVE else []), "--workers", str(int(N_JOBS))]
    print(f"Task 8 with N_JOBS = {N_JOBS} ({'solving' if SOLVE else 'checking saved plans only'})", flush=True)
    run_cvar.main()
