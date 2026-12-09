"""Solver module: run HiGHS and report plainly whether a solution was found."""
import time
from dataclasses import dataclass

import pyomo.environ as pyo


@dataclass
class SolveReport:
    status: str  # e.g. optimal, infeasible
    is_optimal: bool
    objective: float | None
    seconds: float
    method: str


def solve(model, method="simplex"):
    """Solve with HiGHS. method is 'simplex' or 'ipm' (interior point).

    A solution is loaded into the model only if the solver proves optimality, so
    results from a failed solve can't be read by mistake.
    """
    solver = pyo.SolverFactory("appsi_highs")
    solver.highs_options = {"solver": method, "output_flag": False}
    start = time.perf_counter()
    result = solver.solve(model, load_solutions=False)
    seconds = time.perf_counter() - start
    status = str(result.solver.termination_condition)
    optimal = pyo.check_optimal_termination(result)
    objective = None
    if optimal:
        model.solutions.load_from(result)
        objective = float(pyo.value(model.total_cost))
    return SolveReport(status, optimal, objective, seconds, method)
