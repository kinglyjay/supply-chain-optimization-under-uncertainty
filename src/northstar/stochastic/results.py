"""Results module: save and reload solved problems, and turn them into tables.

A problem is saved as every scenario's variable values (gzip JSON), so the plain run can rebuild the
models, reload the values and re-check every plan without solving again, as for Layer 5.
"""
import gzip
import json
from types import SimpleNamespace

import pandas as pd
import pyomo.environ as pyo

from northstar.integrated import solve as staged

from . import model as sm
from . import solve as ssolve

COSTS = [("cost_production", "Production"), ("cost_setup", "Changeovers"), ("cost_labor", "Regular labor"), ("cost_overtime", "Overtime"),
         ("cost_transport", "Handling and per-case transport"), ("cost_trips", "Truck trips"), ("cost_premium", "Premium trucks"), ("cost_holding", "Holding"),
         ("cost_late", "Late delivery"), ("cost_churn", "Expected churn"), ("cost_shortage", "Lost sales"), ("cost_fill", "95% shortfall penalty"),
         ("cost_shift_tiebreak", "Shift tie-break")]


def _enc(values):
    return {name: [[list(k) if isinstance(k, tuple) else k, v] for k, v in data.items()] for name, data in values.items()}


def _dec(values):
    return {name: {tuple(k) if isinstance(k, list) else k: v for k, v in rows} for name, rows in values.items()}


def _report(r):
    return None if r is None else {k: getattr(r, k) for k in ("status", "is_optimal", "has_solution", "objective", "bound", "gap", "nodes", "seconds")}


def snapshot(m):
    """Every variable's values under its local name. Inside the stochastic program a block's variables are
    named "scenario_5.make"; the local name "make" is what a rebuilt scenario model uses."""
    return {v.local_name: {i: pyo.value(v[i], exception=False) for i in v} for v in m.component_objects(pyo.Var, descend_into=False)}


def save_problem(problem, path, meta=None):
    data = {"name": problem.name, "expected": problem.expected, "lower": problem.lower, "note": problem.note,
            "stage1": None if problem.stage1 is None else _enc(problem.stage1), "report": _report(problem.report), "meta": meta or {},
            "runs": {str(sid): {"values": _enc(snapshot(run.model)), "report": _report(run.report)} for sid, run in problem.runs.items()}}
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(data, fh)


def load_problem(path, inst, setup, res, scenarios, settings):
    """Rebuild each scenario's model, reload its values, and return the Problem as it was solved."""
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        data = json.load(fh)
    runs = {}
    by_id = {s.id: s for s in scenarios}
    for sid, saved in data["runs"].items():
        sid = int(sid)
        if data["name"] == "EV":
            from dataclasses import replace

            from . import scenarios as sc

            demand, frac = sc.mean_scenario(scenarios, inst.plants, inst.periods)
            m = sm.build_scenario(replace(inst, demand=demand), setup, res, frac, settings)
        else:
            m = ssolve._block(inst, setup, res, by_id[sid], settings, integer=data["name"] != "SP")
        staged.restore(m, _dec(saved["values"]))
        runs[sid] = ssolve.Run(m, SimpleNamespace(**saved["report"]) if saved["report"] else None)
    stage1 = None if data["stage1"] is None else _dec(data["stage1"])
    report = SimpleNamespace(**data["report"]) if data["report"] else None
    return ssolve.Problem(data["name"], runs, data["expected"], data["lower"], stage1, report, data["note"], {"meta": data["meta"]})


def _v(m, name):
    return float(pyo.value(getattr(m, name))) if hasattr(m, name) else 0.0


def scenario_table(problem, inst, res, scenarios):
    """One row per scenario: cost parts, service and recourse use."""
    rows = []
    for s in scenarios:
        m = problem.runs[s.id].model
        demand = sum(s.demand.values())
        lost = sum(pyo.value(m.short[k]) for k in m.short)
        late = sum(pyo.value(m.deliver[k, f, d, j]) for (k, f, d, j) in m.deliver if j > 0) if hasattr(m, "deliver") else 0.0
        row = {"Problem": problem.name, "Scenario": s.id, "Probability": s.probability, "Outage": f"{s.outage.plant} days {s.outage.start}-{s.outage.end}" if s.outage else "",
               "Demand": demand, "Lost cases": lost, "Late cases": late, "Eventual fill": 1 - lost / demand, "On-time fill": 1 - (lost + late) / demand,
               "Overtime hours": sum(pyo.value(m.overtime[k]) for k in m.overtime) if hasattr(m, "overtime") else 0.0, "Extra trips": sum(pyo.value(m.extra_trips[k]) for k in m.extra_trips),
               "Premium truck-days": sum(pyo.value(m.extra_trucks[k]) for k in m.extra_trucks), "Changeovers": sum(round(pyo.value(m.changeover[k])) for k in m.changeover)}
        for name, label in COSTS:
            row[label] = _v(m, name)
        row["Total"] = _v(m, "cost_total")
        rows.append(row)
    return pd.DataFrame(rows)


def expected_costs(table):
    """Probability-weighted cost parts of a scenario table."""
    labels = [label for _, label in COSTS] + ["Total", "Lost cases", "Late cases", "Overtime hours", "Extra trips", "Premium truck-days"]
    return {label: float((table["Probability"] * table[label]).sum()) for label in labels}


def stage1_table(problem, inst, res):
    """The shared stage-1 plan: shift-days, workers and booked trips per plant or lane."""
    s1 = problem.stage1
    rows = []
    for p in inst.plants:
        rows.append({"Item": f"{p} shift-days open", "Value": sum(v for (q, k, t), v in s1["shift_open"].items() if q == p)})
        rows.append({"Item": f"{p} worker-shifts", "Value": sum(v for (q, k, t), v in s1["workers"].items() if q == p)})
    for a in sorted(inst.lanes):
        rows.append({"Item": f"{a} booked trips", "Value": sum(v for (b, t), v in s1["booked"].items() if b == a)})
    return pd.DataFrame(rows)
