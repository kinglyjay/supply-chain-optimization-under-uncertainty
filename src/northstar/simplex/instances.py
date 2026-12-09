"""Benchmark instances, and conversion of the Pyomo LP into plain matrices.

The matrices come from the same Pyomo model that HiGHS solves, so every solver works
on exactly the same LP. Small instances are cut down from the real NorthStar data.
"""
from dataclasses import replace

import numpy as np
import pyomo.environ as pyo
from pyomo.repn import generate_standard_repn

from .standard_form import GeneralLP


def lp_from_model(model):
    """Read a linear Pyomo model into a GeneralLP."""
    variables = list(model.component_data_objects(pyo.Var, active=True))
    index = {id(v): j for j, v in enumerate(variables)}
    objective = next(model.component_data_objects(pyo.Objective, active=True))
    repn = generate_standard_repn(objective.expr)
    c = np.zeros(len(variables))
    for v, coef in zip(repn.linear_vars, repn.linear_coefs):
        c[index[id(v)]] += coef
    constant = float(repn.constant or 0.0)

    rows, senses, b, names = [], [], [], []
    for con in model.component_data_objects(pyo.Constraint, active=True):
        r = generate_standard_repn(con.body)
        row = np.zeros(len(variables))
        for v, coef in zip(r.linear_vars, r.linear_coefs):
            row[index[id(v)]] += coef
        shift = float(r.constant or 0.0)
        if con.equality:
            rows.append(row); senses.append("="); b.append(pyo.value(con.upper) - shift); names.append(con.name)
            continue
        if con.has_ub():
            rows.append(row); senses.append("<="); b.append(pyo.value(con.upper) - shift); names.append(con.name)
        if con.has_lb():
            rows.append(row); senses.append(">="); b.append(pyo.value(con.lower) - shift); names.append(con.name)
    return GeneralLP(c, np.array(rows), senses, np.array(b), [v.name for v in variables], names, constant=constant)


def truncate(inst, horizon):
    """The first days of an instance, with everything else unchanged."""
    days = list(range(1, horizon + 1))
    return replace(inst, periods=days, demand={k: v for k, v in inst.demand.items() if k[2] <= horizon})


def small_northstar(inst, horizon=6, tightness=1.75):
    """One plant, one DC, two markets, one family, a few days, from the real data.

    Includes a 2-day lane and every constraint type. Sizing follows the full model's rules,
    applied to this smaller demand:
        line hours = C x hours per case x mean daily demand of the kept markets
        DC opening stock = 3 days, plant opening stock = 1 day of kept demand
        DC ending target = full target x kept share of the family's demand at that DC
    """
    plant, dc, markets, family = "P1", "D2", ["M3", "M5"], "F1"
    days = list(range(1, horizon + 1))
    lanes = {a: l for a, l in inst.lanes.items() if a in (f"{plant}-{dc}", f"{dc}-{markets[0]}", f"{dc}-{markets[1]}")}
    demand = {(k, family, t): inst.demand[k, family, t] for k in markets for t in days}
    daily = sum(demand.values()) / horizon
    all_served = sum(inst.demand[k, family, t] for k in ("M3", "M4", "M5") for t in inst.periods) / len(inst.periods)
    return replace(
        inst,
        periods=days, plants=[plant], dcs=[dc], markets=markets, families=[family],
        lanes=lanes,
        hours_per_case={(plant, family): inst.hours_per_case[plant, family]},
        unit_cost={(plant, family): inst.unit_cost[plant, family]},
        line_hours={plant: tightness * inst.hours_per_case[plant, family] * daily},
        holding_cost={(n, family): inst.holding_cost[n, family] for n in [plant, dc, *markets]},
        initial_inventory={(plant, family): daily, (dc, family): 3 * daily, **{(k, family): inst.initial_inventory[k, family] for k in markets}},
        storage={n: inst.storage[n] for n in [plant, dc, *markets]},
        dock={n: inst.dock[n] for n in [plant, dc, *markets]},
        demand=demand,
        shortage_penalty={(k, family): inst.shortage_penalty[k, family] for k in markets},
        fill_rate={k: inst.fill_rate[k] for k in markets},
        overtime_cap={plant: inst.overtime_cap[plant]},
        overtime_cost={plant: inst.overtime_cost[plant]},
        ending_stock={(dc, family): inst.ending_stock[dc, family] * daily / all_served, **{(k, family): inst.ending_stock[k, family] for k in markets}},
    )
