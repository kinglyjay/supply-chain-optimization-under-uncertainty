"""Solve module: the problems behind VSS, EVPI and the CVaR frontier.

EV    one model with mean demand and expected plant hours. Its stage-1 plan is the "deterministic" plan.
EEV   the EV plan's stage 1 fixed, each scenario's stage 2 solved on its own, then weighted by probability.
WS    each scenario solved on its own with its own stage 1 (perfect information), then weighted.
SP    the stochastic program: one stage 1 for all scenarios, each with its own stage 2.

    VSS  = EEV - SP     what planning for uncertainty is worth, compared with planning for the average
    EVPI = SP - WS      what knowing the future in advance would be worth

Every solve stops at a gap or time limit, so each value has a proven range [lower bound, plan cost].

Parallel solving (owner, 2026-11-09). Solves that don't depend on each other (the scenarios of EEV, WS and
every scoring, and the small group problems) run side by side in separate processes, each with a few
threads, set by parallel_workers and threads_per_solve in the config. A worker builds its own model,
solves it and returns the variable values. The main process rebuilds the same model and loads those
values, so every check runs exactly as before. With parallel_workers = 1 everything runs one at a time.
"""
import math
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace

import pyomo.environ as pyo

from northstar.integrated import solve as staged
from northstar.milp import solver

from . import model as sm
from . import risk
from . import scenarios as sc


@dataclass
class Run:
    """One solved model with its report."""

    model: object
    report: object


@dataclass
class Problem:
    """A problem's result over all scenarios: per-scenario runs, plus the expected cost and its proven range."""

    name: str
    runs: dict  # scenario id -> Run (for SP, the scenario's block inside the stochastic program)
    expected: float  # probability-weighted plan cost
    lower: float  # proven lower bound on the true value
    stage1: dict = None  # the shared stage-1 plan (EEV, SP); None for WS
    report: object = None  # SP and EV: the single solve's report
    note: str = ""
    extra: dict = field(default_factory=dict)


@dataclass
class Start:
    """A complete plan to start a search from: stage 1 plus each scenario's recourse values and cost."""

    name: str
    stage1: dict
    values: dict  # scenario id -> {var name: {index: value}}
    costs: dict  # scenario id -> scenario cost


def snapshot(m):
    """Every variable's values under its local name ("make", not "scenario_5.make")."""
    return {v.local_name: {i: pyo.value(v[i], exception=False) for i in v} for v in m.component_objects(pyo.Var, descend_into=False)}


def scenario_cost(run):
    """A scenario's own plan cost, read from its block (inside SP the report's objective is the expectation)."""
    return float(pyo.value(run.model.cost_total))


def to_start(problem, ids=None):
    ids = problem.runs.keys() if ids is None else ids
    return Start(problem.name, problem.stage1, {i: snapshot(problem.runs[i].model) for i in ids}, {i: scenario_cost(problem.runs[i]) for i in ids})


def _threads(s, parallel):
    t = s.get("threads_per_solve") if parallel else s.get("threads")
    return t or None


def _solve(m, s, kind, warm=False, parallel=False):
    return solver.solve(m, s[f"{kind}_seconds"], s["mip_gap"], threads=_threads(s, parallel), max_nodes=s.get(f"{kind}_nodes"), engine=s["engine"], warmstart=warm)


def _block(inst, setup, res, scenario, s, integer=True):
    return sm.build_scenario(sc.scenario_instance(inst, scenario), setup, res, scenario.capacity_fraction(inst.plants, inst.periods), s, stage1_integer=integer)


def _map(fn, jobs, workers):
    """Run fn over the jobs, in order. Separate processes when workers > 1 (spawn, so it behaves the same on Windows and Linux)."""
    if workers <= 1 or len(jobs) <= 1:
        return [fn(*j) for j in jobs]
    with ProcessPoolExecutor(max_workers=min(workers, len(jobs)), mp_context=multiprocessing.get_context("spawn")) as pool:
        return list(pool.map(fn, *zip(*jobs)))


def whole_trucks(m):
    """Make a scenario's stage-2 truck decisions whole numbers: extra trips, premium trucks and trips sent."""
    for name in ("extra_trips", "extra_trucks", "trips"):
        for v in getattr(m, name).values():
            v.domain = pyo.NonNegativeIntegers


def _scenario_model(inst, setup, res, scen, s, stage1, whole):
    m = _block(inst, setup, res, scen, s)
    if whole:
        whole_trucks(m)
    if stage1 is not None:
        sm.fix_stage1(m, stage1)
    return m


def _scenario_job(inst, setup, res, scen, s, stage1, whole, kind, parallel):
    """Worker: build one scenario's model, solve it, return its values and report (picklable)."""
    m = _scenario_model(inst, setup, res, scen, s, stage1, whole)
    r = _solve(m, s, kind, parallel=parallel)
    return snapshot(m) if r.has_solution else None, r


def _solve_scenarios(inst, setup, res, plans, scenarios, s, kind, whole=False):
    """Solve every (plan, scenario) pair, in parallel if configured. plans: [stage1 or None]. Returns [[Run]]."""
    workers = int(s.get("parallel_workers") or 1)
    parallel = workers > 1
    jobs = [(inst, setup, res, scen, s, stage1, whole, kind, parallel) for stage1 in plans for scen in scenarios]
    out = _map(_scenario_job, jobs, workers)
    runs, k = [], 0
    for stage1 in plans:
        row = {}
        for scen in scenarios:
            values, r = out[k]
            k += 1
            m = _scenario_model(inst, setup, res, scen, s, stage1, whole)  # same model, rebuilt here for checking
            if values is not None:
                staged.restore(m, values)
            row[scen.id] = Run(m, r)
        runs.append(row)
    return runs


def _summarize(name, runs, scenarios, stage1):
    infeasible = [x.id for x in scenarios if not runs[x.id].report.has_solution]
    if infeasible:
        return Problem(name, runs, float("inf"), float("inf"), stage1, note=f"no feasible recourse in scenarios {infeasible}")
    expected = sum(x.probability * runs[x.id].report.objective for x in scenarios)
    lower = sum(x.probability * (runs[x.id].report.bound if runs[x.id].report.bound is not None else runs[x.id].report.objective) for x in scenarios)
    return Problem(name, runs, expected, lower, stage1)


def solve_ev(inst, setup, res, scenarios, s):
    demand, frac = sc.mean_scenario(scenarios, inst.plants, inst.periods)
    m = sm.build_scenario(replace(inst, demand=demand), setup, res, frac, s)
    r = _solve(m, s, "ev")
    if not r.has_solution:
        raise RuntimeError(f"The EV problem found no plan: {r.status}")
    return Problem("EV", {0: Run(m, r)}, r.objective, r.bound if r.bound is not None else float("-inf"), sm.stage1_values(m), r)


def evaluate_many(inst, setup, res, scenarios, plans, s, whole=False):
    """Score several stage-1 plans on every scenario. plans: [(name, stage1)]. All solves share one parallel pool."""
    rows = _solve_scenarios(inst, setup, res, [p for _, p in plans], scenarios, s, "recourse", whole)
    return [_summarize(name, runs, scenarios, stage1) for (name, stage1), runs in zip(plans, rows)]


def evaluate(inst, setup, res, scenarios, stage1, s, name="EEV", whole=False):
    """Fix a stage-1 plan and solve every scenario's recourse. Infeasible scenarios make the plan's cost infinite.

    whole: re-solve the recourse with whole extra trips and premium trucks (the whole-truck check).
    """
    return evaluate_many(inst, setup, res, scenarios, [(name, stage1)], s, whole)[0]


def wait_and_see(inst, setup, res, scenarios, s):
    runs = _solve_scenarios(inst, setup, res, [None], scenarios, s, "ws")[0]
    bad = [x.id for x in scenarios if not runs[x.id].report.has_solution]
    if bad:
        raise RuntimeError(f"Scenarios {bad} have no plan even with perfect information")
    return _summarize("WS", runs, scenarios, None)


def objective_value(costs, probs, lam=0.0, alpha=0.95):
    """Expected cost + lam x CVaR_alpha of a plan's scenario costs ({id: cost}, {id: probability})."""
    ids = sorted(costs)
    c, p = [costs[i] for i in ids], [probs[i] for i in ids]
    e = sum(ci * pi for ci, pi in zip(c, p))
    return e + (lam * risk.cvar(c, p, alpha) if lam else 0.0)


def solve_sp(inst, setup, res, scenarios, s, start=None, lam=0.0, alpha=0.95, seconds_key="sp", parallel=False):
    """The extensive form over `scenarios`, minimizing expected cost + lam x CVaR (lam = 0: the plain SP).

    start: a Problem or Start whose stage 1 and per-scenario recourse form a feasible plan. If the search
    ends no better than it, the start is kept, so the result is never worse than the start.
    """
    if isinstance(start, Problem):
        start = to_start(start, [x.id for x in scenarios]) if start.expected < float("inf") else None
    probs = {x.id: x.probability for x in scenarios}
    blocks = {x.id: _block(inst, setup, res, x, s, integer=False) for x in scenarios}
    sp = sm.build_sp(blocks, probs)
    if lam:
        sm.add_cvar(sp, blocks, probs, lam, alpha)

    def load_start(fix):
        for sid, vals in start.values.items():
            staged.restore(blocks[sid], vals)
        for name in sm.STAGE1:
            for i, v in start.stage1[name].items():
                getattr(sp, name)[i].set_value(v)
                if fix:
                    getattr(sp, name)[i].fix()
        if lam:
            sm.set_cvar_start(sp, start.costs, probs, alpha)
        if fix:
            for b in blocks.values():
                for v in b.component_data_objects(pyo.Var):
                    if v.value is not None:
                        v.fix()

    if start is not None:
        load_start(False)
    r = _solve(sp, s, seconds_key, warm=start is not None, parallel=parallel)
    start_obj = objective_value(start.costs, probs, lam, alpha) if start is not None else math.inf
    kept = start is not None and (not r.has_solution or r.objective > start_obj + 1e-6)
    if kept:
        load_start(True)
        bound = r.bound
        r = solver.solve(sp, s["recourse_seconds"], s["mip_gap"], threads=_threads(s, parallel), engine=s["engine"])
        r.bound = bound
        r.gap = (r.objective - bound) / r.objective if bound is not None else None
        r.status = "start plan kept"
    if not r.has_solution:
        raise RuntimeError(f"The stochastic program found no plan: {r.status}")
    runs = {sid: Run(b, r) for sid, b in blocks.items()}
    expected = sum(probs[sid] * scenario_cost(runs[sid]) for sid in runs)
    return Problem("SP" if not lam else f"CVaR SP lambda {lam:g}", runs, expected, r.bound if r.bound is not None else float("-inf"), sm.stage1_values(sp), r,
                   note=f"{start.name} kept: the search found nothing cheaper" if kept else "", extra={"model": sp, "objective": r.objective})


def _group_job(inst, setup, res, sub, s, start, lam, alpha, parallel):
    """Worker: solve one small group problem; return its stage-1 plan and a summary (picklable)."""
    p = solve_sp(inst, setup, res, sub, s, start=start, lam=lam, alpha=alpha, seconds_key="group", parallel=parallel)
    return p.stage1, {"small_objective": p.extra["objective"], "small_bound": p.lower, "small_status": p.report.status, "small_seconds": p.report.seconds}


def group_candidates(inst, setup, res, scenarios, s, groups, start_problem, lam=0.0, alpha=0.95, label="Group"):
    """Candidate stage-1 plans from small groups of scenarios (sample-average approximation).

    Each group is solved as its own small stochastic program (equal weights, objective expected cost +
    lam x CVaR, started from start_problem's plan), then the commitments it picks are scored exactly on ALL
    scenarios. A scored plan is a plan anyone could follow, so the best score is a valid plan for the full
    problem. Groups are fixed in the config before any run. Group solves run side by side when configured.
    Returns [(group number, group ids, small-problem summary, scored Problem)].
    """
    by_id = {x.id: x for x in scenarios}
    jobs, meta = [], []
    gw = int(s.get("group_workers") or 1)
    gs = {**s, "threads_per_solve": s.get("threads_per_group") or s.get("threads_per_solve")}
    for g, ids in enumerate(groups, start=1):
        members = [by_id[i] for i in ids if i in by_id]
        if not members:
            continue
        sub = [replace(m, probability=1.0 / len(members)) for m in members]
        jobs.append((inst, setup, res, sub, gs, to_start(start_problem, [m.id for m in members]), lam, alpha, gw > 1))
        meta.append((g, [m.id for m in members]))
    solved = _map(_group_job, jobs, gw)
    names = [f"{label} {g} plan" for g, _ in meta]
    scored = evaluate_many(inst, setup, res, scenarios, list(zip(names, [st for st, _ in solved])), s)
    return [(g, ids, summary, p) for (g, ids), (_, summary), p in zip(meta, solved, scored)]


def values(ev, eev, ws, sp):
    """VSS and EVPI with their proven ranges.

    Two facts sharpen the ranges. WS <= SP always (perfect information can't cost more), so WS's proven
    lower bound is also a lower bound on SP: the best SP floor is the larger of the two. And the true
    VSS and EVPI can never be negative (WS <= SP <= EEV), so their ranges start at 0 at the lowest.
    """
    sp_floor = max(sp.lower, ws.lower)
    return {
        "EV": ev.expected, "EV lower bound": ev.lower,
        "EEV": eev.expected, "EEV lower bound": eev.lower,
        "WS": ws.expected, "WS lower bound": ws.lower,
        "SP": sp.expected, "SP lower bound": sp.lower, "SP best floor (max of SP and WS bounds)": sp_floor,
        "VSS": eev.expected - sp.expected, "VSS low": max(0.0, eev.lower - sp.expected), "VSS high": eev.expected - sp_floor,
        "EVPI": sp.expected - ws.expected, "EVPI low": max(0.0, sp_floor - ws.expected), "EVPI high": sp.expected - ws.lower,
        "VSS % of EEV": (eev.expected - sp.expected) / eev.expected, "EVPI % of SP": (sp.expected - ws.expected) / sp.expected,
        "VSS high % of EEV": (eev.expected - sp_floor) / eev.expected,
    }
