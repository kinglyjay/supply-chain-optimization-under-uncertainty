"""Two-phase revised simplex, written from scratch. See docs/revised_simplex.md.

Each iteration, with basis B and non-basis N:
    1. Solve B x_B = b                     current basic values
    2. Solve B' y = c_B                    simplex multipliers
    3. r_j = c_j - y'A_j for j in N        reduced costs
    4. If every r_j >= 0, stop: optimal.
    5. Choose an entering j with r_j < 0.
    6. Solve B d = A_j                     how basic values change as j increases
    7. If d <= 0, stop: unbounded.
    8. theta = min x_B[i] / d[i] over d[i] > 0, and row i's variable leaves.
    9. Swap them in the basis.

No inverse is ever formed. numpy.linalg.solve factorizes B by LU with partial pivoting,
and the basis is refactorized fresh every iteration, so rounding errors can't accumulate.
It's dense, which is fine for teaching and small models, but not how HiGHS is built.
"""
import time
from dataclasses import dataclass, field

import numpy as np

from .standard_form import to_standard_form

OPTIMAL, INFEASIBLE, UNBOUNDED, ITERATION_LIMIT = "optimal", "infeasible", "unbounded", "iteration_limit"


@dataclass
class Result:
    status: str
    objective: float = None
    x: np.ndarray = None
    duals: np.ndarray = None  # per original row: dZ/d(b_i), the same convention as HiGHS
    iterations_phase1: int = 0
    iterations_phase2: int = 0
    degenerate_pivots: int = 0
    bland_activated_at: int = None
    seconds: float = 0.0
    log: list = field(default_factory=list)
    message: str = ""
    basis_names: list = None
    phase1_objective: float = None
    removed_rows: list = field(default_factory=list)
    standard_form: object = None
    z: np.ndarray = None
    final_basis: list = None


@dataclass
class Options:
    tolerance: float = 1e-9
    pivot_tolerance: float = 1e-9
    feasibility_tolerance: float = 1e-7
    max_iterations: int = 100000
    bland_after_degenerate: int = 25  # consecutive degenerate pivots before anti-cycling starts
    always_bland: bool = False
    keep_log: bool = True


def _iterate(A, b, c, basis, allowed, phase, opts, result, names):
    """Run simplex iterations until optimal or unbounded. Changes basis in place."""
    m, n = A.shape
    allowed = np.asarray(allowed)
    use_bland = opts.always_bland
    degenerate_run = 0
    count = 0
    total_so_far = result.iterations_phase1 + result.iterations_phase2
    while True:
        if total_so_far + count >= opts.max_iterations:
            return ITERATION_LIMIT, count
        B = A[:, basis]
        x_B = np.linalg.solve(B, b)
        y = np.linalg.solve(B.T, c[basis])
        reduced = c - y @ A
        reduced[basis] = 0.0  # exactly zero by definition
        candidates = allowed[reduced[allowed] < -opts.tolerance]
        if candidates.size == 0:
            return OPTIMAL, count

        if use_bland:
            entering = int(candidates.min())  # Bland: lowest index
        else:
            entering = int(candidates[np.argmin(reduced[candidates])])  # Dantzig: most negative

        d = np.linalg.solve(B, A[:, entering])
        positive = d > opts.pivot_tolerance
        if not positive.any():
            result.log.append(_entry(phase, count, names, entering, None, reduced[entering], np.inf, c[basis] @ x_B, False, use_bland)) if opts.keep_log else None
            return UNBOUNDED, count

        ratios = np.full(m, np.inf)
        ratios[positive] = np.maximum(x_B[positive], 0.0) / d[positive]
        theta = ratios.min()
        ties = np.flatnonzero(ratios <= theta + opts.tolerance)
        # Lowest variable index among ties (Bland's rule), and it also keeps pivots away from tiny d.
        position = ties[np.argmin(np.array(basis)[ties])]
        leaving = basis[position]

        degenerate = theta <= opts.tolerance
        if opts.keep_log:
            result.log.append(_entry(phase, count, names, entering, leaving, reduced[entering], theta, c[basis] @ x_B + reduced[entering] * theta, degenerate, use_bland))
        basis[position] = entering
        count += 1

        if degenerate:
            result.degenerate_pivots += 1
            degenerate_run += 1
            if degenerate_run >= opts.bland_after_degenerate and not use_bland:
                use_bland = True
                result.bland_activated_at = total_so_far + count
        else:
            degenerate_run = 0
            use_bland = opts.always_bland


def _entry(phase, iteration, names, entering, leaving, reduced_cost, theta, objective, degenerate, bland):
    return {
        "phase": phase, "iteration": iteration + 1, "entering": names[entering], "leaving": None if leaving is None else names[leaving],
        "reduced_cost": float(reduced_cost), "step_theta": float(theta), "objective_after": float(objective), "degenerate": bool(degenerate), "rule": "Bland" if bland else "Dantzig",
    }


def solve(lp, options=None):
    """Solve a GeneralLP by the two-phase revised simplex."""
    opts = options or Options()
    start = time.perf_counter()
    result = Result(status="unknown")
    sf = to_standard_form(lp)
    result.standard_form = sf
    A0, b0, c0 = sf.A, sf.b, sf.c
    m, n = A0.shape

    # Phase I set-up. A row whose slack has coefficient +1 already has a basic variable.
    # Every other row gets an artificial variable.
    basis = [-1] * m
    for j, kind in enumerate(sf.kind):
        if kind == "slack":
            basis[sf.source[j]] = j
    artificial_rows = [i for i in range(m) if basis[i] < 0]
    if artificial_rows:
        columns = np.zeros((m, len(artificial_rows)))
        for k, i in enumerate(artificial_rows):
            columns[i, k] = 1.0
            basis[i] = n + k
        A = np.hstack([A0, columns])
    else:
        A = A0
    names = sf.names + [f"artificial[{sf.row_names[i]}]" for i in artificial_rows]

    active_rows = list(range(m))
    b = b0.copy()
    if artificial_rows:
        c_phase1 = np.zeros(A.shape[1])
        c_phase1[n:] = 1.0
        status, count = _iterate(A, b, c_phase1, basis, np.arange(A.shape[1]), 1, opts, result, names)
        result.iterations_phase1 = count
        if status == ITERATION_LIMIT:
            result.status, result.message = status, "Iteration limit reached in Phase I."
            result.seconds = time.perf_counter() - start
            return result
        x_B = np.linalg.solve(A[:, basis], b)
        result.phase1_objective = float(c_phase1[basis] @ x_B)
        if result.phase1_objective > opts.feasibility_tolerance:
            result.status = INFEASIBLE
            result.message = f"Phase I minimum of the artificials is {result.phase1_objective:.6g}, above zero, so no feasible point exists."
            result.seconds = time.perf_counter() - start
            return result

        # An artificial can stay basic at zero. Pivot it out if possible, otherwise its row is redundant.
        position = 0
        while position < len(basis):
            if basis[position] < n:
                position += 1
                continue
            B = A[np.ix_(active_rows, basis)]
            row_of_inverse = np.linalg.solve(B.T, np.eye(len(basis))[position])
            pivots = row_of_inverse @ A[np.ix_(active_rows, range(n))]
            pivots[[j for j in basis if j < n]] = 0.0
            usable = np.flatnonzero(np.abs(pivots) > 1e-7)
            if usable.size:
                basis[position] = int(usable[np.argmax(np.abs(pivots[usable]))])
                position += 1
            else:
                result.removed_rows.append(sf.row_names[active_rows[position]])
                del active_rows[position]
                del basis[position]
        A = A[np.ix_(active_rows, range(n))]
        b = b[active_rows]

    # Phase II. Artificials no longer exist.
    status, count = _iterate(A, b, c0, basis, np.arange(n), 2, opts, result, names)
    result.iterations_phase2 = count
    result.seconds = time.perf_counter() - start
    if status == UNBOUNDED:
        result.status, result.message = UNBOUNDED, "An improving direction has no limit, so the objective is unbounded."
        return result
    if status == ITERATION_LIMIT:
        result.status, result.message = status, "Iteration limit reached in Phase II."
        return result

    B = A[:, basis]
    x_B = np.linalg.solve(B, b)
    y = np.linalg.solve(B.T, c0[basis])
    z = np.zeros(n)
    z[basis] = x_B
    x = sf.recover(z)
    duals = np.zeros(m)
    duals[active_rows] = y
    duals = duals * sf.row_sign  # undo any row multiplied by -1
    result.status = OPTIMAL
    result.x = x
    result.z = z
    result.duals = duals
    result.objective = float(lp.c @ x + lp.constant)
    result.basis_names = [names[j] for j in basis]
    result.final_basis = list(basis)
    result.seconds = time.perf_counter() - start
    return result


def verify(lp, result, tolerance=1e-6):
    """Check an answer against the LP, using nothing the algorithm computed except x and duals."""
    x, y = result.x, result.duals
    activity = lp.A @ x
    checks = []

    def add(name, value, passed):
        checks.append({"check": name, "value": float(value), "passed": bool(passed)})

    worst = 0.0
    for a, sense, b in zip(activity, lp.senses, lp.b):
        if sense == "<=":
            worst = max(worst, a - b)
        elif sense == ">=":
            worst = max(worst, b - a)
        else:
            worst = max(worst, abs(a - b))
    add("Primal feasibility: largest row violation", worst, worst <= tolerance)
    free = set(lp.free)
    low = min((x[j] for j in range(len(x)) if j not in free), default=0.0)
    add("Non-negativity: lowest variable", low, low >= -tolerance)
    reduced = lp.c - y @ lp.A
    worst_rc = min((reduced[j] for j in range(len(x)) if j not in free), default=0.0)
    add("Dual feasibility: lowest reduced cost", worst_rc, worst_rc >= -tolerance)
    sign_error = 0.0
    for value, sense in zip(y, lp.senses):
        if sense == "<=":
            sign_error = max(sign_error, value)  # raising a "<=" limit can't raise a minimum cost
        elif sense == ">=":
            sign_error = max(sign_error, -value)
    add("Dual signs match each row's direction: largest error", sign_error, sign_error <= tolerance)
    dual_objective = float(y @ lp.b + lp.constant)
    gap = abs(dual_objective - result.objective)
    add("Strong duality: |primal - dual|", gap, gap <= tolerance * max(1.0, abs(result.objective)))
    product = float(np.max(np.abs(y * (activity - lp.b)))) if len(y) else 0.0
    add("Complementary slackness, rows: largest product", product, product <= tolerance * 100)
    product = float(np.max(np.abs(reduced * x))) if len(x) else 0.0
    add("Complementary slackness, variables: largest product", product, product <= tolerance * 100)
    return checks
