"""Formulation module: the two-stage stochastic model, as an extension of the validated Layer 5.

Each scenario gets its own copy of Layer 5, built by northstar.integrated.model and then changed in
four ways only:
    1. Trucks. Regular trips are booked in stage 1 (owner, Task 7): `booked`, whole trips, fixed before
       anything is known, and paid whether used or not. In stage 2 the plan may add trips, but only on
       premium trucks: `extra_trips`, and the premium trucks that carry them. Stage-2 truck counts are
       continuous (owner), so each scenario's recourse is an LP apart from changeovers.
    2. Outages. On an outage day a plant's line hours and overtime are scaled by the scenario's
       capacity fraction (0 in the data).
    3. Fill rate (ruling A1). The 95% target becomes soft: each case of shortfall below it costs
       fill_penalty_multiple x the market's price, on top of the lost-sales penalty.
    4. Objective. The scenario's cost is kept as an Expression, cost_total, so the stochastic program
       can weight it by the scenario's probability.

Stage 1 (decided at the root, the same in every scenario): shift_open, workers, booked.
Stage 2 (decided per scenario): production, changeovers (ruling A2), run hours, overtime, shipments,
stock, late deliveries, lost sales, extra trips and premium trucks.

The stochastic program gives each scenario its own copy of the stage-1 variables and ties every copy
to one root variable with explicit nonanticipativity constraints. Dropping those constraints gives the
wait-and-see problem; fixing the root gives EEV.
"""
import math

import pyomo.environ as pyo

from northstar.integrated.model import build_integrated, running_hours

STAGE1 = ("shift_open", "workers", "booked")


def _trip_bound(inst, res, a):
    cap = inst.dock.get(inst.lanes[a].dest, float("inf")) if inst.options.dock else float("inf")
    return (0, math.ceil(cap / res.truck_capacity) if math.isfinite(cap) else None)


def market_price(inst):
    """Each market's demand-weighted price per case, used to price shortfall below the 95% target."""
    out = {}
    for k in inst.markets:
        d = {f: sum(inst.demand[k, f, t] for t in inst.periods) for f in inst.families}
        total = sum(d.values())
        if total <= 0:  # no demand, so no shortfall either; any price will do
            out[k] = sum(inst.shortage_penalty[k, f] for f in inst.families) / len(inst.families)
        else:
            out[k] = sum(d[f] * inst.shortage_penalty[k, f] for f in inst.families) / total
    return out


def build_scenario(inst, setup, res, capacity_fraction, settings, stage1_integer=True):
    """One scenario's Layer 5 copy with the four changes above.

    stage1_integer: True when the model is solved on its own (EV, wait-and-see, EEV); False inside the
    stochastic program, where the root variables carry the integrality and the copies equal them.
    """
    m = build_integrated(inst, setup, res, workforce=True, trucks=True, shift_tiebreak=settings["shift_tiebreak"])
    P, T = inst.plants, inst.periods
    index = list(m.trips.index_set())

    # 1. Trucks: booked regular trips (stage 1) plus extra trips on premium trucks (stage 2).
    m.booked = pyo.Var(index, domain=pyo.NonNegativeIntegers if stage1_integer else pyo.NonNegativeReals, bounds=lambda m, a, t: _trip_bound(inst, res, a))
    if not stage1_integer:
        for v in m.shift_open.values():
            v.domain = pyo.UnitInterval
        for v in m.workers.values():
            v.domain = pyo.NonNegativeReals
    for v in m.trips.values():
        v.domain = pyo.NonNegativeReals
    for v in m.extra_trucks.values():
        v.domain = pyo.NonNegativeReals
    m.extra_trips = pyo.Var(index, domain=pyo.NonNegativeReals)
    m.trip_split = pyo.Constraint(index, rule=lambda m, a, t: m.trips[a, t] == m.booked[a, t] + m.extra_trips[a, t])
    m.del_component(m.fleet_limit)

    def on_road(var, t):
        return sum(var[a, j] for (a, j) in index if j <= t <= j + 2 * inst.lanes[a].lead_time - 1)

    m.fleet_regular = pyo.Constraint(T, rule=lambda m, t: on_road(m.booked, t) <= res.fleet_size)
    m.fleet_premium = pyo.Constraint(T, rule=lambda m, t: on_road(m.extra_trips, t) <= m.extra_trucks[t])

    # 2. Outages: hours and overtime scaled down on outage days.
    reduced = [(p, t) for p in P for t in T if capacity_fraction[p, t] < 1.0]
    ot = (lambda m, p, t: m.overtime[p, t]) if inst.options.overtime else (lambda m, p, t: 0.0)
    m.outage_hours = pyo.Constraint(reduced, rule=lambda m, p, t: running_hours(m, inst, setup, p, t) <= capacity_fraction[p, t] * inst.line_hours[p] + ot(m, p, t))
    if inst.options.overtime:
        m.outage_overtime = pyo.Constraint(reduced, rule=lambda m, p, t: m.overtime[p, t] <= capacity_fraction[p, t] * inst.overtime_cap[p])

    # 3. Soft fill-rate target (A1).
    m.del_component(m.fill_rate)
    m.fill_shortfall = pyo.Var(inst.markets, domain=pyo.NonNegativeReals)

    def fill_soft(m, k):
        lost = sum(m.short[k, f, t] for f in inst.families for t in T)
        total = sum(inst.demand[k, f, t] for f in inst.families for t in T)
        return lost - (1 - inst.fill_rate[k]) * total <= m.fill_shortfall[k]

    m.fill_soft = pyo.Constraint(inst.markets, rule=fill_soft)
    price = market_price(inst)
    m.cost_fill = pyo.Expression(expr=settings["fill_penalty_price_multiple"] * sum(price[k] * m.fill_shortfall[k] for k in inst.markets))

    # 4. The scenario's cost as an Expression.
    m.cost_total = pyo.Expression(expr=m.total_cost.expr + m.cost_fill)
    m.del_component(m.total_cost)
    m.total_cost = pyo.Objective(expr=m.cost_total, sense=pyo.minimize)
    return m


def build_sp(blocks, probabilities):
    """The extensive form: one block per scenario, root stage-1 variables, nonanticipativity.

    blocks: {scenario_id: model from build_scenario(..., stage1_integer=False)}.
    """
    sp = pyo.ConcreteModel(name="NorthStar_Layer6_TwoStage")
    first = next(iter(blocks.values()))
    sp.shift_open = pyo.Var(first.shift_open.index_set(), domain=pyo.Binary)
    sp.workers = pyo.Var(first.workers.index_set(), domain=pyo.NonNegativeIntegers)
    sp.booked = pyo.Var(first.booked.index_set(), domain=pyo.NonNegativeIntegers, bounds=lambda m, a, t: (first.booked[a, t].lb, first.booked[a, t].ub))
    sp.scenarios = pyo.Set(initialize=sorted(blocks))
    for s, b in blocks.items():
        b.total_cost.deactivate()
        sp.add_component(f"scenario_{s}", b)

    rows = [(s, name, i) for s in sorted(blocks) for name in STAGE1 for i in getattr(blocks[s], name)]
    sp.na_index = pyo.Set(initialize=[(s, name, *i) for s, name, i in rows], dimen=None)

    def na(sp, s, name, *i):
        i = i[0] if len(i) == 1 else tuple(i)
        return getattr(blocks[s], name)[i] == getattr(sp, name)[i]

    sp.nonanticipativity = pyo.Constraint(sp.na_index, rule=na)
    sp.total_cost = pyo.Objective(expr=sum(probabilities[s] * blocks[s].cost_total for s in blocks), sense=pyo.minimize)
    return sp


def add_cvar(sp, blocks, probabilities, lam, alpha):
    """Task 8: objective = expected cost + lam x CVaR_alpha, by the Rockafellar-Uryasev formulation.

        eta (VaR threshold, free)      v_s >= C_s - eta,  v_s >= 0      (excess loss of scenario s)
        CVaR = eta + 1/(1 - alpha) x sum_s p_s v_s
    For discrete scenarios this is exact: at the optimum eta is the alpha-VaR and CVaR the mean cost of the
    worst (1 - alpha) of probability, counting part of the boundary scenario when needed.
    """
    ids = sorted(blocks)
    sp.var_threshold = pyo.Var(domain=pyo.Reals)
    sp.excess = pyo.Var(ids, domain=pyo.NonNegativeReals)
    sp.excess_def = pyo.Constraint(ids, rule=lambda sp, s: sp.excess[s] >= blocks[s].cost_total - sp.var_threshold)
    sp.expected_cost = pyo.Expression(expr=sum(probabilities[s] * blocks[s].cost_total for s in ids))
    sp.cvar = pyo.Expression(expr=sp.var_threshold + sum(probabilities[s] * sp.excess[s] for s in ids) / (1.0 - alpha))
    sp.del_component(sp.total_cost)
    sp.total_cost = pyo.Objective(expr=sp.expected_cost + lam * sp.cvar, sense=pyo.minimize)


def set_cvar_start(sp, costs, probabilities, alpha):
    """Starting values for eta and the excess variables, consistent with a starting plan's scenario costs."""
    from . import risk

    ids = sorted(costs)
    eta = risk.var([costs[s] for s in ids], [probabilities[s] for s in ids], alpha)
    sp.var_threshold.set_value(eta)
    for s in ids:
        sp.excess[s].set_value(max(costs[s] - eta, 0.0))


def stage1_values(m):
    """The stage-1 decisions of a solved model (a scenario block or the stochastic program's root)."""
    return {name: {i: round(pyo.value(getattr(m, name)[i])) for i in getattr(m, name)} for name in STAGE1}


def fix_stage1(m, values):
    for name in STAGE1:
        var = getattr(m, name)
        for i in var:
            var[i].fix(values[name][i])
