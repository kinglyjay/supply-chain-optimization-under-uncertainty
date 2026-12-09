"""Formulation module: Layer 5 as an extension of the validated 4b MILP. See docs/integrated_formulation.md.

4b is built first by northstar.milp.model and not edited, except that its objective is restated
with the new cost terms. Two blocks can be switched on separately:

WORKFORCE   shifts open or closed, whole workers per shift, the labor-hours rule (owner, A3):
            the line runs only while a crew of 12 is present, so a shift with W workers can run
            the line for at most G * W / crew hours. Workers are assigned to the plant, whose one
            line makes either family, so each worker-hour is counted once.
TRUCKS      whole truck trips per lane and day, premium trucks beyond the fleet, and a fleet limit
            where a truck on a lane with lead time L is busy for 2L days (out and back).
            Trip cost is paid per trip, so the per-case share of trip cost (F6) must be off.
"""
import math

import pyomo.environ as pyo

from northstar.milp.model import build_changeover_model


def running_hours(m, inst, setup, p, t):
    """Line hours used on a day: making goods plus changeovers. Changeovers need the crew too."""
    moves = [(f, g) for f in inst.families for g in inst.families if f != g]
    return sum(inst.hours_per_case[p, f] * m.make[p, f, t] for f in inst.families) + sum(setup.changeover_hours[p, f, g] * m.changeover[p, f, g, t] for f, g in moves)


def add_workforce(m, inst, setup, res, shift_tiebreak=0.0):
    P, T, K = inst.plants, inst.periods, res.shifts
    ot = (lambda p, t: m.overtime[p, t]) if inst.options.overtime else (lambda p, t: 0.0)
    m.shift_open = pyo.Var(P, K, T, domain=pyo.Binary)  # sigma
    m.workers = pyo.Var(P, K, T, domain=pyo.NonNegativeIntegers)  # omega

    # Shift availability.
    m.shift_available = pyo.Constraint(P, K, T, rule=lambda m, p, k, t: m.shift_open[p, k, t] <= res.available[p, k, t])
    # Workers only on open shifts, up to the shift's limit. This is the shift-worker link.
    m.worker_limit = pyo.Constraint(P, K, T, rule=lambda m, p, k, t: m.workers[p, k, t] <= res.max_workers[p, k] * m.shift_open[p, k, t])
    # Shifts are interchangeable apart from their worker limits, so open them in order. Valid only when
    # each later shift is no better than the one before; checked here rather than assumed.
    ordered = [(p, K[i], K[i + 1]) for p in P for i in range(len(K) - 1)
               if res.max_workers[p, K[i + 1]] <= res.max_workers[p, K[i]] and res.shift_hours[p, K[i + 1]] == res.shift_hours[p, K[i]]
               and all(res.available[p, K[i + 1], t] <= res.available[p, K[i], t] for t in T)]
    m.shift_order = pyo.Constraint([(p, a, b, t) for p, a, b in ordered for t in T], rule=lambda m, p, a, b, t: m.shift_open[p, b, t] <= m.shift_open[p, a, t])

    # Line time is split across shifts, because a worker on one shift can't cover another shift's hours.
    m.run_hours = pyo.Var(P, K, T, domain=pyo.NonNegativeReals)  # r: hours the line runs in shift k
    m.split_time = pyo.Constraint(P, T, rule=lambda m, p, t: running_hours(m, inst, setup, p, t) <= sum(m.run_hours[p, k, t] for k in K) + ot(p, t))
    # A shift runs the line for at most its length, and only while it's open.
    m.staffed_time = pyo.Constraint(P, K, T, rule=lambda m, p, k, t: m.run_hours[p, k, t] <= res.shift_hours[p, k] * m.shift_open[p, k, t])
    # Labor-hours rule (T1): every running hour needs the whole crew, from that shift's workers.
    # Overtime hours come with a full crew, paid at the overtime rate.
    m.labor_hours = pyo.Constraint(P, K, T, rule=lambda m, p, k, t: res.crew[p] * m.run_hours[p, k, t] <= res.shift_hours[p, k] * m.workers[p, k, t])
    # Overtime only extends a day with an open shift (ruling A4), up to its cap.
    if inst.options.overtime:
        m.del_component(m.overtime_cap)
        first = K[0]
        m.overtime_cap = pyo.Constraint(P, T, rule=lambda m, p, t: m.overtime[p, t] <= inst.overtime_cap[p] * (m.shift_open[p, first, t] if ordered else sum(m.shift_open[p, k, t] for k in K)))

    m.cost_labor = pyo.Expression(expr=sum(res.regular_rate[p] * res.shift_hours[p, k] * m.workers[p, k, t] for p in P for k in K for t in T))
    # Tie-break (owner, T5): opening a shift costs nothing by itself under the labor-hours rule, so
    # among equally cheap plans prefer the fewest open shifts. 0.01 CU per shift-day; not a real cost.
    m.cost_shift_tiebreak = pyo.Expression(expr=shift_tiebreak * sum(m.shift_open[p, k, t] for p in P for k in K for t in T))


def add_trucks(m, inst, res):
    if inst.options.trip_cost_share:
        raise ValueError("Whole trips are counted, so the per-case share of trip cost (F6) must be off: load the instance with trip_cost_share=False.")
    T = inst.periods
    index = sorted({(a, t) for a, f, t in m.ship.index_set()})

    def trip_bound(m, a, t):
        dest = inst.lanes[a].dest
        cap = inst.dock.get(dest, float("inf")) if inst.options.dock else float("inf")
        return (0, math.ceil(cap / res.truck_capacity) if math.isfinite(cap) else None)

    m.trips = pyo.Var(index, domain=pyo.NonNegativeIntegers, bounds=trip_bound)  # n
    m.extra_trucks = pyo.Var(T, domain=pyo.NonNegativeIntegers, bounds=(0, res.max_extra))  # e

    # Shipments on a lane and day can't exceed the capacity of the trips sent.
    m.truck_capacity = pyo.Constraint(index, rule=lambda m, a, t: sum(m.ship[a, f, t] for f in inst.families) <= res.truck_capacity * m.trips[a, t])
    # Fleet: a truck sent on day j on a lane with lead time L is out for days j .. j + 2L - 1.
    def fleet(m, t):
        busy = sum(m.trips[a, j] for (a, j) in index if j <= t <= j + 2 * inst.lanes[a].lead_time - 1)
        return busy <= res.fleet_size + m.extra_trucks[t]
    m.fleet_limit = pyo.Constraint(T, rule=fleet)

    m.cost_trips = pyo.Expression(expr=sum(res.trip_cost[a] * m.trips[a, t] for a, t in index))
    m.cost_premium = pyo.Expression(expr=res.premium_cost * sum(m.extra_trucks[t] for t in T))


def build_integrated(inst, setup, res, workforce=True, trucks=True, m_kind="tight", shift_tiebreak=0.0):
    m = build_changeover_model(inst, setup, m_kind)
    m.name = "NorthStar_Layer5_Integrated"
    if workforce:
        add_workforce(m, inst, setup, res, shift_tiebreak)
    if trucks:
        add_trucks(m, inst, res)
    m.cost_labor = m.cost_labor if workforce else pyo.Expression(expr=0.0)
    m.cost_shift_tiebreak = m.cost_shift_tiebreak if workforce else pyo.Expression(expr=0.0)
    m.cost_trips = m.cost_trips if trucks else pyo.Expression(expr=0.0)
    m.cost_premium = m.cost_premium if trucks else pyo.Expression(expr=0.0)
    m.del_component(m.total_cost)
    m.total_cost = pyo.Objective(
        expr=m.cost_production + m.cost_holding + m.cost_transport + m.cost_shortage + m.cost_overtime + m.cost_late + m.cost_churn + m.cost_setup + m.cost_labor + m.cost_trips + m.cost_premium + m.cost_shift_tiebreak,
        sense=pyo.minimize,
    )
    return m
