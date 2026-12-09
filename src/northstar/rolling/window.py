"""The planning model for one day of the rolling horizon: Layer 5 over a window, from the current state.

On day tau the planner sees the window days tau .. tau+W-1 (cut at day 21) as window days 1 .. n:
    demand        the current forecast for those days (never realized future demand)
    opening stock the real stock at every plant, DC and market at the start of day tau
    pipeline      shipments already on the road, arriving on window day i = real day tau+i-1
    line setup    the family each line is set up for at the start of day tau
    trucks        trucks sent before tau that are still out (busy 2L days) use up fleet on early days
    outages       outages already known: hours and overtime scaled down on their window days
    backlog       customers still waiting from earlier days: deliverable within what's left of their
                  3-day grace period, at the late penalty and churn of their total delay, or lost
    terminal      the approved ending-stock targets at the window's last day, so no plan empties stock
The model is Layer 5 (build_integrated) with late delivery and the soft 95% target (A1, S3), plus the
fleet, outage and backlog pieces above.
"""
import math
from dataclasses import dataclass, replace

import pyomo.environ as pyo

from northstar.integrated.data import ResourceData
from northstar.integrated.model import build_integrated, running_hours
from northstar.lp.model import arrivals
from northstar.stochastic.model import market_price


@dataclass
class State:
    """Everything the planner and the executor know at the start of a day."""

    day: int
    stock: dict  # (node, family) -> cases, plants, DCs and markets
    pipeline: list  # (lane, family, ship day, arrival day, cases)
    line: dict  # plant -> family the line is set up for
    trucks_out: list  # (lane, ship day, trips): to know which trucks are still busy
    backlog: list  # [market, family, due day, cases] still owed to customers
    known_outages: list  # (plant, first day, last day), only those that have started


def window_days(tau, W, horizon):
    return list(range(tau, min(tau + W - 1, horizon) + 1))


def window_instance(inst, setup, res, tau, W, forecast, state):
    """The Layer 5 data for the window starting on day tau. inst must already have late delivery on."""
    days = window_days(tau, W, inst.horizon)
    n = len(days)
    periods = list(range(1, n + 1))
    real = {i: days[i - 1] for i in periods}
    demand = {(k, f, i): float(forecast[k, f, real[i]]) for k in inst.markets for f in inst.families for i in periods}
    pipeline = {}
    for lane, f, _, arrive, cases in state.pipeline:
        i = arrive - tau + 1
        if 1 <= i <= n:
            pipeline[lane, f, i] = pipeline.get((lane, f, i), 0.0) + cases
    inst_w = replace(inst, periods=periods, demand=demand, initial_inventory=dict(state.stock), initial_pipeline=pipeline)
    setup_w = replace(setup, initial_setup=dict(state.line))
    res_w = ResourceData(**{**res.__dict__, "available": {(p, k, i): res.available[p, k, real[i]] for p in inst.plants for k in res.shifts for i in periods}})
    frac = {(p, i): 1.0 for p in inst.plants for i in periods}
    for plant, first, last in state.known_outages:
        for i in periods:
            if first <= real[i] <= last:
                frac[plant, i] = 0.0
    busy = {i: sum(trips for lane, sent, trips in state.trucks_out if sent <= real[i] <= sent + 2 * inst.lanes[lane].lead_time - 1 and sent < tau) for i in periods}
    G = inst.late.grace
    backlog = [(k, f, tau - due, cases) for k, f, due, cases in state.backlog if cases > 1e-9 and tau - due <= G]
    return inst_w, setup_w, res_w, frac, busy, backlog, real


def build_window_model(inst_w, setup_w, res_w, frac, busy, backlog, s):
    """Layer 5 on the window, with the soft 95% target, known outages, busy trucks and the backlog."""
    m = build_integrated(inst_w, setup_w, res_w, workforce=True, trucks=True, shift_tiebreak=s["shift_tiebreak"])
    P, T, F, K = inst_w.plants, inst_w.periods, inst_w.families, inst_w.markets
    G = inst_w.late.grace

    # Known outages.
    reduced = [(p, t) for p in P for t in T if frac[p, t] < 1.0]
    m.outage_hours = pyo.Constraint(reduced, rule=lambda m, p, t: running_hours(m, inst_w, setup_w, p, t) <= frac[p, t] * inst_w.line_hours[p] + m.overtime[p, t])
    m.outage_overtime = pyo.Constraint(reduced, rule=lambda m, p, t: m.overtime[p, t] <= frac[p, t] * inst_w.overtime_cap[p])

    # Trucks sent before the window and still out use up fleet.
    index = list(m.trips.index_set())
    m.del_component(m.fleet_limit)
    m.fleet_limit = pyo.Constraint(T, rule=lambda m, t: sum(m.trips[a, j] for (a, j) in index if j <= t <= j + 2 * inst_w.lanes[a].lead_time - 1) + busy[t] <= res_w.fleet_size + m.extra_trucks[t])

    # Backlog: item b = (market, family, days already late, cases), deliverable on window day 1 + j.
    items = list(range(len(backlog)))
    pairs = [(b, j) for b in items for j in range(0, G - backlog[b][2] + 1) if 1 + j in T]
    m.backlog_deliver = pyo.Var(pairs, domain=pyo.NonNegativeReals)
    m.backlog_lost = pyo.Var(items, domain=pyo.NonNegativeReals)
    m.backlog_split = pyo.Constraint(items, rule=lambda m, b: sum(m.backlog_deliver[c, j] for c, j in pairs if c == b) + m.backlog_lost[b] == backlog[b][3])

    def handed(m, k, f, t):
        return sum(m.backlog_deliver[b, j] for b, j in pairs if backlog[b][0] == k and backlog[b][1] == f and 1 + j == t)

    old = m.market_balance
    rows = list(old.index_set())
    m.del_component(old)

    def balance(m, k, f, t):
        prev = inst_w.initial_inventory[k, f] if t == 1 else m.stock[k, f, t - 1]
        today = sum(m.deliver[k, f, t - j, j] for j in range(G + 1) if t - j >= 1)
        return m.stock[k, f, t] == prev + arrivals(m, inst_w, k, f, t) - today - handed(m, k, f, t)

    m.market_balance = pyo.Constraint(rows, rule=balance)
    clv = inst_w.late.clv
    m.cost_backlog = pyo.Expression(expr=sum((inst_w.late.penalty[backlog[b][2] + j] + inst_w.late.churn[backlog[b][2] + j] * clv[backlog[b][0], backlog[b][1]]) * m.backlog_deliver[b, j] for b, j in pairs)
                                    + sum(inst_w.shortage_penalty[backlog[b][0], backlog[b][1]] * m.backlog_lost[b] for b in items))

    # Soft 95% target (A1, S3), counting backlog lost in the window too.
    m.del_component(m.fill_rate)
    m.fill_shortfall = pyo.Var(K, domain=pyo.NonNegativeReals)

    def fill_soft(m, k):
        lost = sum(m.short[k, f, t] for f in F for t in T) + sum(m.backlog_lost[b] for b in items if backlog[b][0] == k)
        total = sum(inst_w.demand[k, f, t] for f in F for t in T) + sum(backlog[b][3] for b in items if backlog[b][0] == k)
        return lost - (1 - inst_w.fill_rate[k]) * total <= m.fill_shortfall[k]

    m.fill_soft = pyo.Constraint(K, rule=fill_soft)
    price = market_price(inst_w)
    m.cost_fill = pyo.Expression(expr=s["fill_penalty_price_multiple"] * sum(price[k] * m.fill_shortfall[k] for k in K))

    # Elastic limits (rolling-horizon safeguard, documented in decisions.md). Shipments already on the road can't be
    # recalled, so a limit that was met when planned can become impossible once demand differs from the forecast.
    # 1. Storage may overflow only when unavoidable, at a price far above holding.
    nodes = list(inst_w.stock_nodes)
    m.del_component(m.storage_limit)
    m.overflow = pyo.Var(nodes, T, domain=pyo.NonNegativeReals)
    m.storage_limit = pyo.Constraint(nodes, T, rule=lambda m, n, t: sum(m.stock[n, f, t] for f in F) <= inst_w.storage[n] + m.overflow[n, t])
    # 2. Ending-stock targets may fall short, at each case's sales price: more than making and moving it costs, so
    #    emptying stock at the window's end never pays (the terminal condition still holds in effect).
    if hasattr(m, "ending_stock"):
        targets = list(m.ending_stock.index_set())
        m.del_component(m.ending_stock)
        m.end_short = pyo.Var(targets, domain=pyo.NonNegativeReals)
        H = inst_w.horizon
        m.ending_stock = pyo.Constraint(targets, rule=lambda m, n, f: m.stock[n, f, H] + m.end_short[n, f] >= inst_w.ending_stock[n, f])
        top_price = {f: max(inst_w.shortage_penalty[k, f] for k in K) for f in F}
        end_cost = sum(top_price[f] * m.end_short[n, f] for n, f in targets)
    else:
        end_cost = 0.0
    # 3. Dock rows holding only shipments already on the road are history: they can't be changed, so they're skipped.
    if hasattr(m, "dock_limit"):
        for c in list(m.dock_limit.values()):
            if not list(pyo.expr.identify_variables(c.body)):
                c.deactivate()
    m.cost_elastic = pyo.Expression(expr=s.get("overflow_penalty", 50.0) * sum(m.overflow[n, t] for n in nodes for t in T) + end_cost)

    expr = m.total_cost.expr
    m.del_component(m.total_cost)
    m.total_cost = pyo.Objective(expr=expr + m.cost_fill + m.cost_backlog + m.cost_elastic, sense=pyo.minimize)
    return m


def plan_day(m, inst_w, res_w, i):
    """The decisions of window day i, as plain numbers (what the executor carries out)."""
    v = lambda x: max(0.0, float(pyo.value(x)))
    P, F = inst_w.plants, inst_w.families
    moves = [(f, g) for f in F for g in F if f != g]
    return {
        "make": {(p, f): v(m.make[p, f, i]) for p in P for f in F},
        "start_state": {p: next(f for f in F if pyo.value(m.line_state[p, f, i]) > 0.5) for p in P},
        "end_state": {p: next(f for f in F if pyo.value(m.line_state[p, f, i + 1]) > 0.5) for p in P},
        "changeovers": {(p, f, g): int(round(pyo.value(m.changeover[p, f, g, i]))) for p in P for f, g in moves},
        "workers": {(p, k): int(round(pyo.value(m.workers[p, k, i]))) for p in P for k in res_w.shifts},
        "shifts": {(p, k): int(round(pyo.value(m.shift_open[p, k, i]))) for p in P for k in res_w.shifts},
        "overtime": {p: v(m.overtime[p, i]) for p in P} if hasattr(m, "overtime") else {p: 0.0 for p in P},
        "ship": {(a, f): v(m.ship[a, f, t]) for (a, f, t) in m.ship if t == i},
        "trips": {a: int(round(pyo.value(m.trips[a, t]))) for (a, t) in m.trips if t == i},
    }
