"""Sensitivity experiments: local ranges from the solver, and full re-solves.

Two different questions, kept apart on purpose:
    Local:   HiGHS ranging says how far ONE number can move before the optimal basis changes.
    Re-solve: change a whole parameter family and solve again. This is always correct, but
             tells you only about the points you tried.
"""
import math
from dataclasses import replace

import numpy as np
import pandas as pd
import pyomo.environ as pyo

from . import duality
from .data import Lane


def scaled(inst, parameter, factor, plants=None):
    """A copy of the instance with one parameter family multiplied by factor."""
    if parameter == "capacity":
        keep = plants or inst.plants
        return replace(inst, line_hours={p: v * factor if p in keep else v for p, v in inst.line_hours.items()})
    if parameter == "storage":
        return replace(inst, storage={n: v * factor for n, v in inst.storage.items()})
    if parameter == "holding":
        return replace(inst, holding_cost={k: v * factor for k, v in inst.holding_cost.items()})
    if parameter == "transport":
        return replace(inst, lanes={a: Lane(l.origin, l.dest, l.lead_time, l.unit_cost * factor) for a, l in inst.lanes.items()})
    if parameter == "shortage":
        return replace(inst, shortage_penalty={k: v * factor for k, v in inst.shortage_penalty.items()})
    if parameter == "demand":
        return replace(inst, demand={k: v * factor for k, v in inst.demand.items()})
    raise ValueError(parameter)


def first_order_change(inst, base, d, parameter, factor):
    """Change in cost predicted from the base solution alone, with no re-solve."""
    delta = factor - 1
    F, T = inst.families, inst.periods
    if parameter == "capacity":
        return -sum(d["mu"][p, t] * inst.line_hours[p] * delta for p in inst.plants for t in T)
    if parameter == "storage":
        return -sum(d["nu"][n, t] * inst.storage[n] * delta for n, t in d["nu"])
    if parameter in ("holding", "transport", "shortage"):
        return base["costs"][parameter] * delta
    if parameter == "demand":
        change = sum(d["lam"][k, f, t] * inst.demand[k, f, t] * delta for k in inst.markets for f in F for t in T)
        change -= sum(d["xi"][key] * inst.demand[key] * delta for key in d["xi"])
        change -= sum(d["phi"][k] * (1 - inst.fill_rate[k]) * sum(inst.demand[k, f, t] for f in F for t in T) * delta for k in d["phi"])
        return change
    raise ValueError(parameter)


def measure(inst, lp):
    """Plain numbers describing a solved plan."""
    x = duality.primal_values(lp)
    m = lp.model
    F, T = inst.families, inst.periods
    made = {p: sum(x["make", p, f, t] for f in F for t in T) for p in inst.plants}
    shipped = {a: sum(x.get(("ship", a, f, t), 0.0) for f in F for t in T) for a in inst.lanes}
    long_lanes = sum(v for a, v in shipped.items() if inst.lanes[a].lead_time == 2)
    total_shipped = sum(shipped.values())
    lost = sum(x["short", k, f, t] for k in inst.markets for f in F for t in T)
    fills = []
    for k in inst.markets:
        demand = sum(inst.demand[k, f, t] for f in F for t in T)
        fills.append(1 - sum(x["short", k, f, t] for f in F for t in T) / demand)
    overtime = sum(v for key, v in x.items() if key[0] == "overtime")
    stock = sum(v for key, v in x.items() if key[0] == "stock")
    d = duality.extract_duals(lp, inst)
    s = duality.slacks(inst, x)
    binding = {name: sum(abs(v) <= 1e-6 for v in s[name].values()) for name in ("mu", "nu", "delta", "phi", "psi")}
    lost_day_one = sum(x["short", k, f, T[0]] for k in inst.markets for f in F)
    return {
        "lost_day_one": lost_day_one,
        "sum_prices": {name: sum(d[name].values()) for name in ("mu", "nu", "delta", "phi", "eps")},
        "costs": {
            "production": pyo.value(m.cost_production), "holding": pyo.value(m.cost_holding), "transport": pyo.value(m.cost_transport),
            "shortage": pyo.value(m.cost_shortage), "overtime": pyo.value(m.cost_overtime),
        },
        "made": made, "lost": lost, "lowest_fill": min(fills), "overtime_hours": overtime, "case_days_of_stock": stock,
        "long_share": long_lanes / total_shipped if total_shipped else 0.0, "binding": binding, "plan": x, "duals": d,
    }


EXPERIMENTS = {
    "capacity": ("Production capacity (all plants)", [0.5, 0.55, 0.6, 0.7, 0.8, 0.9, 0.95, 1.0, 1.05, 1.1, 1.25, 1.5]),
    "storage": ("Inventory capacity (all sites)", [0.5, 0.6, 0.75, 0.9, 1.0, 1.25, 1.5, 2.0]),
    "holding": ("Holding costs", [0.01, 0.1, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0]),
    "transport": ("Transportation costs", [0.25, 0.5, 0.75, 0.9, 1.0, 1.1, 1.25, 1.5, 2.0]),
    "shortage": ("Shortage penalties", [0.02, 0.05, 0.1, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 1.0, 2.0, 5.0]),
    "demand": ("Demand levels", [0.7, 0.8, 0.9, 0.95, 1.0, 1.05, 1.1, 1.2, 1.3, 1.4, 1.5]),
}


def plan_change(base_plan, plan, kind):
    """Share of the base plan's cases that sit somewhere different in the new plan."""
    keys = [k for k in base_plan if k[0] == kind]
    moved = sum(abs(plan.get(k, 0.0) - base_plan[k]) for k in keys)
    total = sum(base_plan[k] for k in keys)
    return moved / (2 * total) if total else 0.0


def run_experiments(inst):
    base_lp = duality.solve_primal(inst)
    base = measure(inst, base_lp)
    d = base["duals"]
    rows = []
    for parameter, (label, factors) in EXPERIMENTS.items():
        for factor in factors:
            test = scaled(inst, parameter, factor)
            lp = duality.solve_primal(test)
            row = {"parameter": parameter, "label": label, "factor": factor, "status": lp.status, "predicted_first_order": base_lp.objective + first_order_change(inst, base, d, parameter, factor)}
            if lp.objective is not None:
                r = measure(test, lp)
                row.update({
                    "total_cost": lp.objective, **{f"cost_{k}": v for k, v in r["costs"].items()},
                    "p1_share": r["made"]["P1"] / max(1e-9, sum(r["made"].values())), "lost_cases": r["lost"], "lowest_fill": r["lowest_fill"],
                    "overtime_hours": r["overtime_hours"], "case_days_of_stock": r["case_days_of_stock"], "two_day_lane_share": r["long_share"],
                    "binding_capacity_rows": r["binding"]["mu"], "binding_storage_rows": r["binding"]["nu"], "binding_dock_rows": r["binding"]["delta"], "binding_fill_rows": r["binding"]["phi"],
                    "production_plan_changed": plan_change(base["plan"], r["plan"], "make"), "shipment_plan_changed": plan_change(base["plan"], r["plan"], "ship"),
                    "lost_cases_day_1": r["lost_day_one"], "sum_capacity_price": r["sum_prices"]["mu"], "sum_storage_price": r["sum_prices"]["nu"],
                    "sum_dock_price": r["sum_prices"]["delta"], "sum_fill_price": r["sum_prices"]["phi"],
                })
                row["change_pct"] = (lp.objective / base_lp.objective - 1) * 100
                row["first_order_error_pct"] = (row["predicted_first_order"] - lp.objective) / lp.objective * 100
            rows.append(row)
    return pd.DataFrame(rows)


def _finite(value):
    return None if value is None or math.isinf(value) or abs(value) >= 1e30 else value


def _row_label(constraint):
    return constraint.name


def ranging_tables(lp):
    """HiGHS's local ranges for every row limit and variable cost."""
    h = lp.highs
    status, ranging = h.getRanging()
    if not ranging.valid:
        raise RuntimeError("HiGHS could not provide ranging")
    data = h.getLp()
    sol = h.getSolution()
    base = h.getInfo().objective_function_value
    rows = []
    for constraint, i in lp.solver._pyomo_con_to_solver_con_map.items():
        lower, upper = data.row_lower_[i], data.row_upper_[i]
        limit = upper if upper < 1e30 else lower
        rows.append({
            "constraint": constraint.name, "limit": limit, "activity": sol.row_value[i], "solver_dual_dZ_dLimit": sol.row_dual[i],
            "range_low": _finite(ranging.row_bound_dn.value_[i]), "objective_at_low": _finite(ranging.row_bound_dn.objective_[i]),
            "range_high": _finite(ranging.row_bound_up.value_[i]), "objective_at_high": _finite(ranging.row_bound_up.objective_[i]),
        })
    cols = []
    names = {}
    for var in lp.model.component_data_objects(pyo.Var):
        names[lp.solver._pyomo_var_to_solver_var_map[id(var)]] = var.name
    for j in range(h.getNumCol()):
        cols.append({
            "variable": names[j], "cost": data.col_cost_[j], "value": sol.col_value[j], "reduced_cost": sol.col_dual[j],
            "cost_low": _finite(ranging.col_cost_dn.value_[j]), "objective_at_low": _finite(ranging.col_cost_dn.objective_[j]),
            "cost_high": _finite(ranging.col_cost_up.value_[j]), "objective_at_high": _finite(ranging.col_cost_up.objective_[j]),
        })
    return pd.DataFrame(rows), pd.DataFrame(cols), base


def envelope_curve(inst, plant, hours):
    """Optimal cost as one plant's daily line hours change, with the shadow price at each point."""
    rows = []
    for h in hours:
        test = replace(inst, line_hours={**inst.line_hours, plant: float(h)})
        lp = duality.solve_primal(test)
        row = {"plant": plant, "hours_per_day": float(h), "status": lp.status, "total_cost": lp.objective}
        if lp.objective is not None:
            d = duality.extract_duals(lp, test)
            row["sum_mu"] = sum(d["mu"][plant, t] for t in test.periods)
            row["slope_from_duals"] = -row["sum_mu"]
        rows.append(row)
    frame = pd.DataFrame(rows)
    frame["numeric_slope"] = np.gradient(frame["total_cost"].astype(float), frame["hours_per_day"])
    return frame
