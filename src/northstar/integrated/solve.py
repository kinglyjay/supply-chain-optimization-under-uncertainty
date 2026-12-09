"""Staged solve for Layer 5. The full model is hard to solve from scratch, mainly because of whole truck trips.

Stage A  workforce block only (no trips): production, changeovers and staffing.
Stage B  Stage A's production, changeovers and staffing fixed; trucks added. This is a complete,
         feasible integrated plan made in two steps (plan, then truck), and a comparison in itself.
Stage C  everything free, started from Stage B's plan. The integrated answer.

Every stage stops at a node limit with fixed threads, so results don't depend on machine speed. The
best proven lower bound comes from Stage C. If Stage C ends no better than its starting plan, the
starting plan is the answer, and its gap is measured against Stage C's bound.
"""
from dataclasses import dataclass

import pyomo.environ as pyo

from northstar.milp import solver

from . import model as integrated_model

FIXED_IN_STAGE_B = ("make", "line_state", "changeover", "shift_open", "workers", "run_hours", "overtime")


@dataclass
class StageResult:
    name: str
    report: object
    values: dict  # var name -> {index: value}, kept so a later stage can start from it


def _snapshot(m):
    return {v.name: {i: pyo.value(v[i]) for i in v} for v in m.component_objects(pyo.Var)}


def _restore(m, values):
    for name, data in values.items():
        var = getattr(m, name, None)
        if var is None:
            continue
        for i, v in data.items():
            if i in var and v is not None:
                lo, hi = var[i].lb, var[i].ub
                v = max(v, lo) if lo is not None else v  # clip solver round-off such as -7e-12
                v = min(v, hi) if hi is not None else v
                var[i].set_value(round(v) if var[i].is_integer() else v)


def solve_staged(inst, setup, res, settings, m_kind="tight", inst_with_share=None):
    """Returns the models and reports for each stage.

    inst_with_share: the same data with the per-case share of trip cost switched on (F6). Stage A has no
    truck block, so without that share it would see transport as nearly free and pick a plan that is
    poor once real trips are added.
    """
    opts = {"mip_heuristic_effort": settings["heuristic_effort"]}
    run = lambda m, nodes, gap, warm=False: solver.solve(m, settings["time_limit_seconds"], gap, threads=settings["threads"], max_nodes=nodes, options=opts, warmstart=warm)

    a = integrated_model.build_integrated(inst_with_share or inst, setup, res, workforce=True, trucks=False, m_kind=m_kind, shift_tiebreak=settings["shift_tiebreak"])
    stage_a = run(a, settings["stage_a_nodes"], settings["mip_gap"])
    if not stage_a.has_solution:
        raise RuntimeError(f"Stage A found no plan: {stage_a.status}")

    b = integrated_model.build_integrated(inst, setup, res, workforce=True, trucks=True, m_kind=m_kind, shift_tiebreak=settings["shift_tiebreak"])
    _restore(b, _snapshot(a))
    for name in FIXED_IN_STAGE_B:
        var = getattr(b, name)
        for i in var:
            var[i].fix(pyo.value(var[i]) if not var[i].is_integer() else round(pyo.value(var[i])))
    stage_b = run(b, settings["stage_b_nodes"], settings["mip_gap"])
    if not stage_b.has_solution:
        raise RuntimeError(f"Stage B found no plan: {stage_b.status}")
    plan_b = _snapshot(b)

    return {"A": (a, stage_a), "B": (b, stage_b)}


def solve_stage_c(inst, setup, res, settings, start_values, start_objective, m_kind="tight"):
    """Stage C: the full model, started from the best complete plan found so far.

    If the search ends no better than its starting plan, the starting plan is kept as the answer, so
    the integrated plan is never worse than a plan it could have chosen. Returns (model, report, kept_start).
    """
    opts = {"mip_heuristic_effort": settings["heuristic_effort"]}
    c = integrated_model.build_integrated(inst, setup, res, workforce=True, trucks=True, m_kind=m_kind, shift_tiebreak=settings["shift_tiebreak"])
    _restore(c, start_values)
    for var in c.component_data_objects(pyo.Var):
        if var.value is None:  # decisions the starting plan didn't have (such as backlog shipments) start at zero
            var.set_value(max(0.0, var.lb) if var.lb is not None else 0.0)
    report = solver.solve(c, settings["time_limit_seconds"], settings["mip_gap"], threads=settings["threads"], max_nodes=settings["stage_c_nodes"], options=opts, warmstart=True)
    if report.has_solution and report.objective <= start_objective + 1e-6:
        return c, report, False
    # Keep the starting plan: fix every decision at its starting value and re-evaluate it in this model.
    keep = integrated_model.build_integrated(inst, setup, res, workforce=True, trucks=True, m_kind=m_kind, shift_tiebreak=settings["shift_tiebreak"])
    _restore(keep, start_values)
    for var in keep.component_objects(pyo.Var):
        for i in var:
            if var[i].value is not None:
                var[i].fix()
    kept = solver.solve(keep, settings["time_limit_seconds"], settings["mip_gap"], threads=settings["threads"])
    kept.bound = report.bound  # the proven lower bound still comes from the Stage C search
    kept.gap = (kept.objective - report.bound) / kept.objective if report.bound is not None else None
    kept.status = f"start plan kept (Stage C search ended at {report.status})"
    kept.nodes, kept.seconds = report.nodes, report.seconds + kept.seconds
    return keep, kept, True


def snapshot(m):
    return _snapshot(m)


def restore(m, values):
    _restore(m, values)


def solve_with_fixed(m, fixed_values, settings, names, nodes=None, warm=False):
    """Fix the named variables at the given values, then solve the rest. Used to cost an earlier plan."""
    _restore(m, fixed_values)
    for name in names:
        var = getattr(m, name)
        for i in var:
            if i in fixed_values.get(name, {}):
                val = fixed_values[name][i]
                var[i].fix(round(val) if var[i].is_integer() else val)
    opts = {"mip_heuristic_effort": settings["heuristic_effort"]}
    return solver.solve(m, settings["time_limit_seconds"], settings["mip_gap"], threads=settings["threads"], max_nodes=nodes or settings["compare_nodes"], options=opts, warmstart=warm)
