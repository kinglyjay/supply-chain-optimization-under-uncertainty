"""Validation module: check a Layer 4 plan without using the model's equations.

The LP's own validator covers the network part unchanged. On top of that, this module walks
each line through the horizon from its initial setup, using the physical rules below written
as plain logic. If the model's constraints allowed something impossible, this walk rejects it.

    Line starts the day in s, and the other family is o.
    no changeover              ends in s, may make s
    s > o                      ends in o, may make s and o
    s > o and o > s            ends in s, may make s and o
    o > s without s > o        impossible: the line isn't on o to leave it
"""
from northstar.lp import validation as lp_validation
from northstar.lp.validation import Check

from . import bounds
from .model import CHANGEOVER, SETUP

TOL = 1e-5


def walk_day(start, other, leave, come_back):
    """Physical rule for one day. Returns (end state, families that may run), or None if impossible."""
    if not leave and not come_back:
        return start, {start}
    if leave and not come_back:
        return other, {start, other}
    if leave and come_back:
        return start, {start, other}
    return None


def validate(inst, setup, sol, tolerance=TOL, require_proof=True):
    # Two checks below test optimality, not feasibility, so they apply only to proved plans.
    proved = sol.base.status == "optimal"
    base = sol.base if require_proof else _as_proved(sol.base)
    checks = lp_validation.validate_solution(inst, base, tolerance)
    add = lambda group, name, passed, detail="": checks.append(Check(group, name, bool(passed), str(detail)))

    make = {(r.node_id, r.product_id, r.day): r.cases for r in sol.base.production.itertuples()}
    overtime = {(r.node_id, r.day): r.hours for r in sol.base.overtime.itertuples()}
    F, T = inst.families, inst.periods

    raw = [*sol.setups.values(), *sol.state.values(), *sol.moves.values()]
    worst = max((abs(v - round(v)) for v in raw), default=0.0)
    add("Binary decisions", "setup and changeover decisions are whole numbers", worst <= tolerance, f"largest distance from 0 or 1: {worst:.2e}")

    hours_lost = {(p, t): 0.0 for p in inst.plants for t in T}
    paid = 0.0
    illegal = []  # production without a setup that allows it

    if sol.mode == SETUP:
        for p in inst.plants:
            for t in T:
                for f in F:
                    if round(sol.setups[p, f, t]):
                        paid += setup.setup_cost[p, f]
                        hours_lost[p, t] += setup.setup_hours[p, f]
                    elif make[p, f, t] > tolerance:
                        illegal.append((p, f, t))
        if proved:
            unused = [k for k, v in sol.setups.items() if round(v) and make[k] <= tolerance and setup.setup_cost[k[0], k[1]] > 0]
            add("Setup logic", "no setup is paid for on a day the family isn't made", not unused, f"{len(unused)} found")

    if sol.mode == CHANGEOVER:
        conflict, wrong_start, broken, bad_end = [], [], [], []
        for p in inst.plants:
            state = setup.initial_setup[p]
            for t in T:
                on = [f for f in F if round(sol.state[p, f, t])]
                if len(on) != 1:
                    conflict.append((p, t, on))
                if on != [state]:
                    wrong_start.append((p, t, on, state))
                other = next(f for f in F if f != state)
                leave, back = round(sol.moves[p, state, other, t]), round(sol.moves[p, other, state, t])
                day = walk_day(state, other, leave, back)
                if day is None:
                    broken.append((p, t))
                    break
                paid += leave * setup.changeover_cost[p, state, other] + back * setup.changeover_cost[p, other, state]
                hours_lost[p, t] = leave * setup.changeover_hours[p, state, other] + back * setup.changeover_hours[p, other, state]
                state, allowed = day
                illegal.extend((p, f, t) for f in F if make[p, f, t] > tolerance and f not in allowed)
            last = [f for f in F if round(sol.state[p, f, inst.horizon + 1])]
            if last != [state]:
                bad_end.append((p, last, state))
        add("Setup logic", "exactly one family is set up at the start of every day", not conflict, f"{len(conflict)} violations")
        add("Setup logic", "each day starts where the walk from the initial setup says it must", not wrong_start, f"{len(wrong_start)} violations")
        add("Setup logic", "no changeover leaves a family the line isn't on", not broken, f"{len(broken)} violations")
        add("Setup logic", "the state after day 21 matches the walk", not bad_end, f"{len(bad_end)} violations")

    add("Setup logic", "nothing is made without an active setup", not illegal, f"{len(illegal)} violations, first {illegal[:2]}")

    excess = max(
        sum(inst.hours_per_case[p, f] * make[p, f, t] for f in F) + hours_lost[p, t] - inst.line_hours[p] - overtime.get((p, t), 0.0)
        for p in inst.plants for t in T
    )
    add("Capacity", "production and changeover hours fit within line hours plus overtime", excess <= tolerance, f"largest excess {excess:.2e} hours")

    if proved:
        over = 0.0
        for p in inst.plants:
            reach = bounds.earliest_arrival(inst, p)
            for f in F:
                for t in T:
                    over = max(over, make[p, f, t] - bounds.need_limit(inst, p, f, t, reach))
        add("Tight bounds", "no batch exceeds what could still be useful", over <= tolerance, f"largest excess {over:.2e} cases")

    gap = abs(paid - sol.block_cost)
    add("Objective", "setup or changeover cost matches a recalculation from the walk", gap <= 1e-3, f"reported {sol.block_cost:,.4f}, recalculated {paid:,.4f}")
    gap = abs(base.objective + paid - sol.objective)
    add("Objective", "total cost = LP cost parts + setup or changeover cost", gap <= max(1e-3, 1e-7 * abs(sol.objective)), f"total {sol.objective:,.4f}")
    return checks


def _as_proved(base):
    """Time-limited runs are reported with their gap, so the LP validator's status check is set aside."""
    from dataclasses import replace

    return replace(base, status="optimal")
