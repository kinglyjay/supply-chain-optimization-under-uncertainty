"""The three policies compared in Task 9, run on the same realized demand and outages.

ROLLING     every morning: update the forecast from what's been seen (R3), learn of outages that have
            started, solve Layer 5 over the next 7 days from the real state (R1), carry out day 1 only.
ONE-SHOT    solve Layer 5 once, on day 0, for all 21 days from the original forecast with no outages
            known, then follow that plan as far as physically possible (R4).
SILOED      the approved Week 5 rule baseline (reorder points from the original forecast, fixed daily
            trucks, make-to-order, unmet demand lost at once), facing the same demand and outages.
"""
import math
import time

import pandas as pd

from northstar.baseline import policy as baseline
from northstar.milp import solver

from . import simulator as sim
from . import window as win


def _solve(m, seconds, s):
    return solver.solve(m, seconds, s["mip_gap"], threads=s.get("threads") or None, engine=s["engine"])


def realized_demand(scenario_demand, multiplier):
    return {k: v * multiplier for k, v in scenario_demand.items()}


def capacity_fraction(inst, outages):
    """The real plant hours: (plant, day) -> share left (0 during an outage)."""
    frac = {(p, t): 1.0 for p in inst.plants for t in inst.periods}
    for plant, first, last in outages:
        for t in range(first, last + 1):
            if (plant, t) in frac:
                frac[plant, t] = 0.0
    return frac


def _today(inst, demand, tau):
    return {(k, f): demand[k, f, tau] for k in inst.markets for f in inst.families}


def _plan_change(prev_next, today_plan):
    """How much today's plan for today differs from yesterday's plan for today: cases and changeovers."""
    if prev_next is None:
        return 0.0, 0
    cases = sum(abs(today_plan["make"].get(k, 0.0) - prev_next["make"].get(k, 0.0)) for k in set(today_plan["make"]) | set(prev_next["make"]))
    moves = sum(abs(today_plan["changeovers"].get(k, 0) - prev_next["changeovers"].get(k, 0)) for k in set(today_plan["changeovers"]) | set(prev_next["changeovers"]))
    return cases, moves


def update_ratio(ratio, forecast, demand, tau, alpha):
    """R3: after seeing day tau, ratio <- (1 - alpha) ratio + alpha x actual / original forecast, per market and family."""
    out = dict(ratio)
    for (k, f), r in ratio.items():
        if forecast[k, f, tau] > 0:
            out[k, f] = (1 - alpha) * r + alpha * demand[k, f, tau] / forecast[k, f, tau]
    return out


def run_rolling(inst, setup, res, forecast, demand, outages, cfg, s, log=None):
    """inst: the base instance with late delivery on. forecast: original forecast; demand: realized demand."""
    ledger = sim.Ledger()
    frac_true = capacity_fraction(inst, outages)
    state = sim.initial_state(inst, setup)
    ratio = {(k, f): 1.0 for k in inst.markets for f in inst.families}
    alpha = cfg["forecast_smoothing"]
    prev_next = None
    for tau in inst.periods:
        state.known_outages = [o for o in outages if o[1] <= tau]  # an outage is known from its first day, with its length (R3)
        current = {(k, f, t): forecast[k, f, t] * ratio[k, f] for k in inst.markets for f in inst.families for t in inst.periods if t >= tau}
        inst_w, setup_w, res_w, frac, busy, backlog, real = win.window_instance(inst, setup, res, tau, cfg["window_days"], current, state)
        m = win.build_window_model(inst_w, setup_w, res_w, frac, busy, backlog, s)
        r = _solve(m, cfg["window_seconds"], s)
        ledger.solves.append((tau, r.status, r.objective, r.gap, r.seconds))
        if not r.has_solution:
            raise RuntimeError(f"Day {tau}: the rolling plan found no solution ({r.status})")
        plan = win.plan_day(m, inst_w, res_w, 1)
        cases, moves = _plan_change(prev_next, plan)
        ledger.plan_changes.append((tau, cases, moves))
        prev_next = win.plan_day(m, inst_w, res_w, 2) if len(inst_w.periods) >= 2 else None
        state, rec = sim.execute_day(inst, setup, res, state, plan, _today(inst, demand, tau), {p: frac_true[p, tau] for p in inst.plants})
        ledger.days.append(rec)
        ratio = update_ratio(ratio, forecast, demand, tau, alpha)  # learn from today's demand (R3)
        if log:
            log(f"    day {tau}: {r.status}, gap {r.gap if r.gap is None else f'{r.gap:.2%}'}, {r.seconds:.0f} s")
    end_stock = sim.finish(inst, state, ledger)
    return ledger, end_stock


def solve_oneshot(inst, setup, res, forecast, cfg, s):
    """The one-shot plan: Layer 5 for days 1-21 from the original forecast, nothing else known. One solve for all experiments."""
    state = sim.initial_state(inst, setup)
    current = {(k, f, t): forecast[k, f, t] for k in inst.markets for f in inst.families for t in inst.periods}
    inst_w, setup_w, res_w, frac, busy, backlog, real = win.window_instance(inst, setup, res, 1, inst.horizon, current, state)
    m = win.build_window_model(inst_w, setup_w, res_w, frac, busy, backlog, s)
    r = _solve(m, cfg["oneshot_seconds"], s)
    if not r.has_solution:
        raise RuntimeError(f"The one-shot plan found no solution ({r.status})")
    plans = {t: win.plan_day(m, inst_w, res_w, t) for t in inst_w.periods}
    return plans, r


def run_oneshot(inst, setup, res, plans, report, demand, outages):
    ledger = sim.Ledger()
    ledger.solves.append((0, report.status, report.objective, report.gap, report.seconds))
    frac_true = capacity_fraction(inst, outages)
    state = sim.initial_state(inst, setup)
    for tau in inst.periods:
        state, rec = sim.execute_day(inst, setup, res, state, plans[tau], _today(inst, demand, tau), {p: frac_true[p, tau] for p in inst.plants})
        ledger.days.append(rec)
        ledger.plan_changes.append((tau, 0.0, 0))
    end_stock = sim.finish(inst, state, ledger)
    return ledger, end_stock


def run_siloed(inst, setup, res, forecast, demand, outages, miles):
    """The Week 5 rule baseline on realized demand and outages, scored with the same accounting."""
    from dataclasses import replace

    frac = capacity_fraction(inst, outages)
    base_inst = replace(inst, demand=dict(forecast))  # its rules use the original forecast
    result = baseline.simulate(base_inst, setup, miles=miles, realized=demand, capacity_fraction=frac)
    ledger = sim.Ledger()
    F = inst.families
    made = {(r.node_id, r.product_id, r.day): r.cases for r in result.production.itertuples()}
    hours = {(r.node_id, r.day): 0.0 for r in result.production.itertuples()}
    for r in result.production.itertuples():
        hours[r.node_id, r.day] += r.line_hours
    ot = {(r.node_id, r.day): r.hours for r in result.overtime.itertuples()}
    stock = {}
    for r in result.inventory.itertuples():
        stock.setdefault(r.day, {})[r.node_id, r.product_id] = r.cases
    lost = {}
    for r in result.shortages.itertuples():
        lost.setdefault(r.day, []).append((r.node_id, r.product_id, r.demand, r.shortage))
    loads = result.loads.groupby(["lane_id", "day"])["cases"].sum()
    per_day_trips = {}
    for lane, n in result.network.trucks.items():
        for t in inst.periods:
            if t + inst.lanes[lane].lead_time <= inst.horizon:
                per_day_trips[lane, t] = n
    G = res.shift_hours[inst.plants[0], res.shifts[0]]
    for t in inst.periods:
        rec = sim._day_record(t)
        for p in inst.plants:
            co = sum(setup.changeover_hours[p, f, g] * result.moves.get((p, f, g, t), 0) for f in F for g in F if f != g)
            run = hours.get((p, t), 0.0) + co
            regular = min(run, inst.line_hours[p] * frac[p, t])
            shifts = math.ceil(regular / G - 1e-9) if regular > 1e-9 else 0  # a full crew for each shift needed
            rec["labor"] += shifts * res.crew[p] * G * res.regular_rate[p]
            rec["overtime_hours"] += ot.get((p, t), 0.0)
            rec["overtime"] += inst.overtime_cost[p] * ot.get((p, t), 0.0)
            for f in F:
                rec["production"] += inst.unit_cost[p, f] * made.get((p, f, t), 0.0)
                rec["production_cases"] += made.get((p, f, t), 0.0)
            for f in F:
                for g in F:
                    if f != g and result.moves.get((p, f, g, t), 0):
                        rec["changeover"] += setup.changeover_cost[p, f, g]
                        rec["changeovers"] += 1
        for (lane, day), n in per_day_trips.items():
            if day == t:
                rec["trips"] += res.trip_cost[lane] * n
                rec["trips_sent"] += n
                c = float(loads.get((lane, t), 0.0))
                rec["cases_shipped"] += c
                rec["handling"] += res.handling[lane] * c
        for k, f, d, short in lost.get(t, []):
            rec["demand"] += d
            rec["on_time"] += d - short
            rec["lost_cases"] += short
            rec["lost_sales"] += inst.shortage_penalty[k, f] * short
        for (n, f), c in stock.get(t, {}).items():
            rec["holding"] += inst.holding_cost.get((n, f), 0.0) * c
            rec["stock_cases"] += c
        ledger.days.append(rec)
        ledger.plan_changes.append((t, 0.0, 0))
    return ledger, stock.get(inst.horizon, {})
