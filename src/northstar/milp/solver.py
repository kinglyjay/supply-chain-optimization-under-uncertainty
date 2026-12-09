"""Solver module: run HiGHS directly on a MILP and report status, bound, gap, nodes and time.

HiGHS is called through Pyomo's LP-format-free direct interface, so the Pyomo model stays the
single source of truth. A solution is loaded whenever one exists, and is_optimal says whether
it was proved optimal, so a time-limited run can never be mistaken for an optimal one.
"""
import math
import time
from dataclasses import dataclass

import pyomo.environ as pyo
from pyomo.contrib.appsi.base import TerminationCondition
from pyomo.contrib.appsi.solvers.highs import Highs


@dataclass
class MILPReport:
    status: str  # optimal, maxTimeLimit, infeasible, ...
    is_optimal: bool  # proved optimal to the requested gap
    has_solution: bool
    objective: float | None
    bound: float | None  # best proven lower bound
    gap: float | None  # (objective - bound) / objective
    nodes: int | None
    seconds: float


def solve(model, time_limit=600.0, gap=1e-4, threads=None, max_nodes=None, options=None, warmstart=False, engine="highs"):
    """time_limit is a safety net. max_nodes is the repeatable stop: with fixed threads, a run doesn't depend on speed.

    engine: "highs" (every layer up to Layer 5, and the default) or "gurobi" (Task 7, owner's choice; needs a licence).
    """
    if engine == "gurobi":
        return _solve_gurobi(model, time_limit, gap, threads, max_nodes, options, warmstart)
    if engine == "cplex":
        return _solve_cplex(model, time_limit, gap, threads, max_nodes, options, warmstart)
    if engine != "highs":
        raise ValueError(f"Unknown solver engine: {engine}")
    solver = Highs()
    solver.config.load_solution = False
    solver.config.stream_solver = False
    solver.config.time_limit = float(time_limit)
    solver.config.mip_gap = gap
    solver.config.warmstart = warmstart  # start from the variables' current values, if they form a feasible plan
    solver.highs_options = {"output_flag": False, "random_seed": 1, "mip_abs_gap": 1e-6}
    if threads:
        solver.highs_options["threads"] = threads
    if max_nodes:
        solver.highs_options["mip_max_nodes"] = int(max_nodes)
    if options:
        solver.highs_options.update(options)  # extra HiGHS settings, such as mip_heuristic_effort
    start = time.perf_counter()
    result = solver.solve(model)
    seconds = time.perf_counter() - start

    optimal = result.termination_condition == TerminationCondition.optimal
    objective = bound = relative = nodes = None
    has_solution = result.best_feasible_objective is not None and math.isfinite(result.best_feasible_objective)
    if has_solution:
        result.solution_loader.load_vars()
        objective = float(pyo.value(model.total_cost))
    info = solver._solver_model.getInfo()
    if math.isfinite(info.mip_dual_bound):
        bound = float(info.mip_dual_bound)
    nodes = int(info.mip_node_count)
    if objective is not None and bound is not None:
        relative = abs(objective - bound) / max(abs(objective), 1e-9)
    return MILPReport(result.termination_condition.name, optimal, has_solution, objective, bound, relative, nodes, seconds)


def _solve_gurobi(model, time_limit, gap, threads, max_nodes, options, warmstart):
    """The same report from Gurobi, through Pyomo's persistent interface. Seed fixed, like HiGHS's random_seed."""
    solver = pyo.SolverFactory("gurobi_persistent")
    solver.set_instance(model)
    params = {"OutputFlag": 0, "TimeLimit": float(time_limit), "MIPGap": gap, "MIPGapAbs": 1e-6, "Seed": 1}
    if threads:
        params["Threads"] = threads
    if max_nodes:
        params["NodeLimit"] = float(max_nodes)
    for k, v in (options or {}).items():
        if not k.startswith("mip_"):  # HiGHS-only settings such as mip_heuristic_effort are skipped
            params[k] = v
    for k, v in params.items():
        solver.set_gurobi_param(k, v)
    start = time.perf_counter()
    solver.solve(load_solutions=False, warmstart=warmstart)
    seconds = time.perf_counter() - start
    g = solver._solver_model
    status = {2: "optimal", 3: "infeasible", 4: "infeasibleOrUnbounded", 5: "unbounded", 8: "maxIterations", 9: "maxTimeLimit"}.get(g.Status, f"status_{g.Status}")
    has_solution = g.SolCount > 0
    objective = bound = relative = None
    if has_solution:
        solver.load_vars()
        objective = float(pyo.value(model.total_cost))
    is_mip = g.IsMIP == 1
    if is_mip and math.isfinite(g.ObjBound):
        bound = float(g.ObjBound)
    elif not is_mip and g.Status == 2:
        bound = objective
    if objective is not None and bound is not None:
        relative = abs(objective - bound) / max(abs(objective), 1e-9)
    nodes = int(g.NodeCount) if is_mip else None
    return MILPReport(status, g.Status == 2, has_solution, objective, bound, relative, nodes, seconds)


_LOG_COUNTER = [0]  # numbers the CPLEX logs written by this process


def _space_free_dir():
    """A writable folder whose path has no spaces.

    Pyomo's CPLEX interface puts quotes around any file path with a space (CPLEX needs them), then opens
    the log and solution files using the quoted name, which fails on Windows ("Invalid argument"). So
    CPLEX's files must live under a path without spaces, such as the system temp folder.
    """
    import os
    import tempfile
    from pathlib import Path

    drive = os.environ.get("SystemDrive", "C:")
    for base in (tempfile.gettempdir(), os.environ.get("PUBLIC"), f"{drive}\\Temp", "/tmp", "/var/tmp"):
        if not base or " " in str(base):
            continue
        folder = Path(base) / "northstar_cplex"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            probe = folder / f"probe_{os.getpid()}.tmp"
            probe.write_text("ok")
            probe.unlink()
            return folder
        except OSError:
            continue
    raise RuntimeError("No folder without spaces could be found for CPLEX's working files. Move the project to a path "
                       "without spaces (e.g. D:\\northstar_task8_cvar) and run again.")


def _solve_cplex(model, time_limit, gap, threads, max_nodes, options, warmstart):
    """The same report from CPLEX, by running the cplex executable (CPLEX Optimization Studio) through Pyomo.

    The executable is used rather than CPLEX's Python package, whose builds are tied to particular Python
    versions. The best bound and node count are read from CPLEX's own log, since the solution file
    doesn't always carry them.

    Every solve's CPLEX log is kept, never deleted, in results/solver_logs/ (or the folder named by the
    NORTHSTAR_SOLVER_LOGS environment variable), named by date, time and a counter.
    """
    import os
    import re
    from datetime import datetime
    from pathlib import Path

    from pyomo.opt import TerminationCondition as TC

    opt = pyo.SolverFactory("cplex")
    if not opt.available(exception_flag=False):
        raise RuntimeError("The cplex executable wasn't found. Add CPLEX Studio's cplex/bin folder to PATH "
                           "(Windows: ...\\cplex\\bin\\x64_win64; Linux: .../cplex/bin/x86-64_linux).")
    # Pyomo writes each option as a CPLEX command, with underscores as spaces: mip_limits_nodes -> set mip limits nodes.
    opt.options["timelimit"] = float(time_limit)
    opt.options["mip_tolerances_mipgap"] = gap
    opt.options["mip_tolerances_absmipgap"] = 1e-6
    opt.options["randomseed"] = 1
    if threads:
        opt.options["threads"] = int(threads)
    if max_nodes:
        opt.options["mip_limits_nodes"] = int(max_nodes)
    for k, v in (options or {}).items():
        if not k.startswith("mip_heuristic"):  # HiGHS-only settings are skipped
            opt.options[k] = v
    import shutil
    import tempfile

    from pyomo.common.tempfiles import TempfileManager

    log_dir = Path(os.environ.get("NORTHSTAR_SOLVER_LOGS") or Path(__file__).resolve().parents[3] / "results" / "solver_logs")
    log_dir.mkdir(parents=True, exist_ok=True)
    _LOG_COUNTER[0] += 1
    log = log_dir / f"cplex_{datetime.now():%Y-%m-%d_%H%M%S}_{os.getpid()}_{_LOG_COUNTER[0]:03d}.log"
    # CPLEX's files must sit under a path without spaces (see _space_free_dir). The log is written there,
    # then moved, never deleted, into log_dir, which may have spaces (e.g. "SEMESTER 5").
    work_log = log if " " not in str(log) else _space_free_dir() / log.name
    if " " in tempfile.gettempdir() and TempfileManager.tempdir is None:
        TempfileManager.tempdir = str(_space_free_dir())  # Pyomo's LP and solution files
    start = time.perf_counter()
    results = opt.solve(model, load_solutions=False, warmstart=warmstart, tee=False, logfile=str(work_log))
    seconds = time.perf_counter() - start
    text = work_log.read_text(errors="replace") if work_log.exists() else ""
    if work_log != log and work_log.exists():
        shutil.move(str(work_log), str(log))  # kept in results/solver_logs for the record

    tc = results.solver.termination_condition
    status = {TC.optimal: "optimal", TC.maxTimeLimit: "maxTimeLimit", TC.infeasible: "infeasible", TC.unbounded: "unbounded"}.get(tc, str(tc))
    if re.search(r"node limit", text, re.IGNORECASE):
        status = "maxIterations"  # node limit, named as HiGHS names it
    has_solution = len(results.solution) > 0
    objective = bound = relative = nodes = None
    if has_solution:
        model.solutions.load_from(results)
        objective = float(pyo.value(model.total_cost))
    bounds = re.findall(r"best bound\s*=\s*([-+0-9.eE]+)", text)
    lb = results.problem.lower_bound
    if bounds:
        bound = float(bounds[-1])
    elif lb is not None and math.isfinite(float(lb)):
        bound = float(lb)
    if status == "optimal" and bound is None:
        bound = objective
    counts = re.findall(r"Nodes\s*=\s*(\d+)", text)
    nodes = int(counts[-1]) if counts else None
    if objective is not None and bound is not None:
        relative = abs(objective - bound) / max(abs(objective), 1e-9)
    return MILPReport(status, status == "optimal", has_solution, objective, bound, relative, nodes, seconds)


def relaxation_bound(model):
    """Objective with binaries relaxed to [0, 1]: what the formulation proves on its own."""
    relaxed = pyo.TransformationFactory("core.relax_integer_vars").create_using(model)
    solver = Highs()
    solver.config.stream_solver = False
    solver.highs_options = {"output_flag": False}
    result = solver.solve(relaxed)
    return float(result.best_feasible_objective)
