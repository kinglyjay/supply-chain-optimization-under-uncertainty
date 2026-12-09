"""Results module: copy a solved Layer 5 model into plain tables, and measure them."""
import pandas as pd
import pyomo.environ as pyo

from northstar.milp import results as milp_results
from northstar.milp.model import CHANGEOVER

from .validation import IntegratedSolution


def extract(model, inst, report, workforce=True, trucks=True):
    raw = lambda var: {k: float(pyo.value(var[k])) for k in var}
    costs = {"labor": float(pyo.value(model.cost_labor)), "trips": float(pyo.value(model.cost_trips)), "premium": float(pyo.value(model.cost_premium)),
             "shift_tiebreak": float(pyo.value(model.cost_shift_tiebreak))}
    extra_cost = sum(costs.values())
    # The 4b part, with its objective excluding the new cost terms so its own checks still add up.
    four_b = milp_results.extract(model, inst, report, CHANGEOVER)
    four_b.objective = report.objective - extra_cost
    four_b.base.objective = four_b.objective - four_b.block_cost
    return IntegratedSolution(
        milp=four_b,
        shifts=raw(model.shift_open) if workforce else {},
        workers=raw(model.workers) if workforce else {},
        trips=raw(model.trips) if trucks else {},
        extra=raw(model.extra_trucks) if trucks else {},
        costs=costs, objective=report.objective,
    )


def metrics(inst, setup, res, sol):
    out = milp_results.metrics(inst, setup, sol.milp)
    out["objective"] = sol.objective
    out["net_cost"] = sol.objective - out["closing_stock_value"]
    out.update({f"cost_{k}": v for k, v in sol.costs.items()})
    T = inst.periods
    if sol.shifts:
        out["shift_days_open"] = int(sum(round(v) for v in sol.shifts.values()))
        out["worker_shifts"] = int(sum(round(v) for v in sol.workers.values()))
        out["average_workers_per_open_shift"] = out["worker_shifts"] / max(out["shift_days_open"], 1)
        for p in inst.plants:
            out[f"shifts_per_day_{p}"] = sum(round(sol.shifts[p, k, t]) for k in res.shifts for t in T) / len(T)
    if sol.trips:
        loads = sol.milp.base.shipments.groupby(["lane_id", "ship_day"])["cases"].sum()
        trips = sum(round(v) for v in sol.trips.values())
        out["truck_trips"] = trips
        out["truck_fill"] = float(loads.sum() / (trips * res.truck_capacity)) if trips else 0.0
        out["premium_truck_days"] = int(sum(round(v) for v in sol.extra.values()))
        on_road = [sum(round(n) for (a, j), n in sol.trips.items() if j <= t <= j + 2 * inst.lanes[a].lead_time - 1) for t in T]
        out["peak_trucks_on_road"] = max(on_road)
        out["average_trucks_on_road"] = sum(on_road) / len(T)
    return out


def workforce_table(inst, res, sol):
    rows = []
    for p in inst.plants:
        for t in inst.periods:
            row = {"node_id": p, "day": t}
            for k in res.shifts:
                row[f"shift_{k}_open"] = round(sol.shifts[p, k, t])
                row[f"shift_{k}_workers"] = round(sol.workers[p, k, t])
            rows.append(row)
    return pd.DataFrame(rows)


def truck_table(inst, res, sol):
    loads = sol.milp.base.shipments.groupby(["lane_id", "ship_day"])["cases"].sum()
    rows = [{"lane_id": a, "ship_day": t, "trips": round(n), "cases": float(loads.get((a, t), 0.0)),
             "fill": float(loads.get((a, t), 0.0)) / (round(n) * res.truck_capacity) if round(n) else None}
            for (a, t), n in sorted(sol.trips.items()) if round(n)]
    return pd.DataFrame(rows, columns=["lane_id", "ship_day", "trips", "cases", "fill"])


def save_plan(sol, path, report=None):
    """Everything needed to rebuild and re-check a plan without solving again."""
    import json

    from northstar.milp.results import MILPSolution  # noqa: F401  (documents the shape)

    enc = lambda d: [[list(k) if isinstance(k, tuple) else k, v] for k, v in d.items()]
    b = sol.milp.base
    data = {
        "objective": sol.objective, "costs": sol.costs, "block_cost": sol.milp.block_cost, "base_objective": b.objective, "base_costs": b.costs,
        "status": b.status, "state": enc(sol.milp.state), "moves": enc(sol.milp.moves), "shifts": enc(sol.shifts), "workers": enc(sol.workers),
        "trips": enc(sol.trips), "extra": enc(sol.extra),
        "tables": {name: getattr(b, name).to_dict("split") for name in ("production", "shipments", "inventory", "shortages", "overtime")},
        "deliveries": None if b.deliveries is None else b.deliveries.to_dict("split"),
        "solver": None if report is None else {"status": report.status, "objective": report.objective, "bound": report.bound, "gap": report.gap, "nodes": report.nodes, "seconds": report.seconds},
    }
    path.write_text(json.dumps(data), encoding="utf-8")


def load_plan(path):
    import json

    from northstar.lp.results import Solution
    from northstar.milp.results import MILPSolution

    data = json.loads(path.read_text(encoding="utf-8"))
    dec = lambda rows: {tuple(k) if isinstance(k, list) else k: v for k, v in rows}
    tables = {name: pd.DataFrame(**split) for name, split in data["tables"].items()}
    deliveries = pd.DataFrame(**data["deliveries"]) if data.get("deliveries") else None
    base = Solution(tables["production"], tables["shipments"], tables["inventory"], tables["shortages"], tables["overtime"], data["base_costs"], data["base_objective"], data["status"], deliveries)
    milp = MILPSolution("changeover", base, data["base_objective"] + data["block_cost"], data["block_cost"], {}, dec(data["state"]), dec(data["moves"]))
    sol = IntegratedSolution(milp, dec(data["shifts"]), dec(data["workers"]), dec(data["trips"]), dec(data["extra"]), data["costs"], data["objective"])
    return sol, data["solver"]


def write_tables(inst, setup, res, sol, folder):
    folder.mkdir(parents=True, exist_ok=True)
    milp_results.write_tables(inst, setup, sol.milp, folder)
    if sol.shifts:
        workforce_table(inst, res, sol).to_csv(folder / "workforce_schedule.csv", index=False, lineterminator="\n")
    if sol.trips:
        truck_table(inst, res, sol).round(4).to_csv(folder / "truck_schedule.csv", index=False, lineterminator="\n")
        pd.DataFrame([{"day": t, "premium_trucks": round(v)} for t, v in sorted(sol.extra.items())]).to_csv(folder / "premium_trucks.csv", index=False, lineterminator="\n")
