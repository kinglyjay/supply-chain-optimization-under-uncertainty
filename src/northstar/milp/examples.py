"""Small hand-calculable examples and exhaustive enumeration for Layer 4.

Each answer was worked out by hand before solving (docs/milp_formulation.md, section 9).

All use one plant P, one DC D, one market M and two families A and B.
    lanes: P-D (L = 1, cost 1 per case), D-M (L = 1, cost 2 per case)
    production: 1 line hour per case, cost 3 per case
So a case costs 6 to make and deliver, and takes at least 2 days. Holding is 1 per case-day
at the plant and 2 at the DC, and the market holds no stock.
"""
import itertools
from dataclasses import dataclass, replace

import pyomo.environ as pyo

from northstar.lp import model as lp_model
from northstar.lp.data import Lane, LPInstance, LPOptions
from northstar.lp.solver import solve as solve_lp

from .data import SetupData
from .model import CHANGEOVER, SETUP
from .validation import walk_day

A, B = "A", "B"


def tiny_instance(horizon, demand, capacity=100.0, penalty=100.0, overtime=False, overtime_cost=5.0, overtime_cap=10.0, h_plant=1.0, h_dc=2.0, plants=("P",)):
    """demand: {(family, day): cases}."""
    F = [A, B]
    lanes = {"D-M": Lane("D", "M", 1, 2.0)}
    for p in plants:
        lanes[f"{p}-D"] = Lane(p, "D", 1, 1.0)
    return LPInstance(
        periods=list(range(1, horizon + 1)),
        plants=list(plants), dcs=["D"], markets=["M"], families=F,
        lanes=lanes,
        hours_per_case={(p, f): 1.0 for p in plants for f in F},
        unit_cost={(p, f): 3.0 for p in plants for f in F},
        line_hours={p: capacity for p in plants},
        holding_cost={**{(p, f): h_plant for p in plants for f in F}, **{("D", f): h_dc for f in F}},
        initial_inventory={**{(p, f): 0.0 for p in plants for f in F}, **{("D", f): 0.0 for f in F}, **{("M", f): 0.0 for f in F}},
        storage={**{p: 1000.0 for p in plants}, "D": 1000.0, "M": 1000.0},
        demand={("M", f, t): float(demand.get((f, t), 0.0)) for f in F for t in range(1, horizon + 1)},
        shortage_penalty={("M", f): penalty for f in F},
        fill_rate={"M": 0.0},
        overtime_cap={p: overtime_cap for p in plants},
        overtime_cost={p: overtime_cost for p in plants},
        options=LPOptions(overtime=overtime),
    )


def tiny_setup(setup_cost=10.0, setup_hours=0.0, ab_cost=4.0, ba_cost=9.0, ab_hours=1.0, ba_hours=2.0, start=A, plants=("P",)):
    return SetupData(
        setup_cost={(p, f): setup_cost for p in plants for f in (A, B)},
        changeover_hours={**{(p, A, B): ab_hours for p in plants}, **{(p, B, A): ba_hours for p in plants}},
        changeover_cost={**{(p, A, B): ab_cost for p in plants}, **{(p, B, A): ba_cost for p in plants}},
        initial_setup={p: start for p in plants},
        setup_hours={(p, f): setup_hours for p in plants for f in (A, B)},
    )


@dataclass
class Example:
    name: str
    mode: str
    instance: LPInstance
    setup: SetupData
    expected_objective: float
    expected_changeovers: int | None  # setups in 4a, changeovers in 4b
    working: str


def all_examples():
    two_days = {(A, 3): 10, (A, 4): 10}
    both = {(A, 3): 10, (B, 3): 10}
    pattern = {(A, 3): 10, (B, 4): 10, (A, 5): 10}
    return [
        Example("H1 4a: dear setup, one batch", SETUP, tiny_instance(4, two_days), tiny_setup(setup_cost=15), 145.0, 1,
                "One batch on day 1: 20 x 6 + setup 15 + 10 cases wait one day at the plant 10 = 145. Two batches cost 120 + 30 = 150."),
        Example("H2 4a: cheap setup, two batches", SETUP, tiny_instance(4, two_days), tiny_setup(setup_cost=5), 130.0, 2,
                "Two batches: 120 + 2 x 5 = 130. One batch costs 120 + 5 + 10 = 135. The tipping point is a setup cost of 10."),
        Example("H3 4b: staying set up is free", CHANGEOVER, tiny_instance(4, two_days), tiny_setup(start=A), 120.0, 0,
                "The line starts on A and stays there, so days 1 and 2 cost 20 x 6 = 120 with no charge. 4a would pay for each day."),
        Example("H4 4b: initial setup matters", CHANGEOVER, tiny_instance(4, two_days), tiny_setup(start=B), 129.0, 1,
                "Same demand, line starts on B. It must switch B to A once, at 9: 120 + 9 = 129."),
        Example("H5 4b: direction A to B", CHANGEOVER, tiny_instance(3, both), tiny_setup(start=A), 124.0, 1,
                "Both families are due day 3, so both must be made on day 1. Starting on A needs A to B at 4: 120 + 4 = 124."),
        Example("H6 4b: direction B to A", CHANGEOVER, tiny_instance(3, both), tiny_setup(start=B), 129.0, 1,
                "Same demand, starting on B needs B to A at 9: 120 + 9 = 129. Only the direction changed, and cost rose 5."),
        Example("H7 4b: changeover time takes capacity", CHANGEOVER, tiny_instance(3, both, capacity=20), tiny_setup(), 218.0, 1,
                "Day 1 has 20 hours, and the changeover takes 1, leaving 19 cases. One is lost: 19 x 6 + 4 + 100 = 218. Without the time it would be 124."),
        Example("H8 4b: overtime can cover changeover time", CHANGEOVER, tiny_instance(3, both, capacity=20, overtime=True), tiny_setup(), 129.0, 1,
                "One overtime hour at 5 is cheaper than one lost case: 20 x 6 + 4 + 5 = 129."),
        Example("H9 4b: switch back when it's cheap", CHANGEOVER, tiny_instance(5, pattern), tiny_setup(start=A, ba_cost=9), 193.0, 2,
                "A day 1, B day 2, A day 3: 30 x 6 + 4 + 9 = 193. Avoiding the return (H10's plan) costs 194, so the return just wins."),
        Example("H10 4b: avoid a dear return", CHANGEOVER, tiny_instance(5, pattern), tiny_setup(start=A, ba_cost=30), 194.0, 1,
                "With B to A at 30, the return costs 214. Instead make A on days 1 and 2, then switch to B on day 2, with no return. 10 cases of A wait one day: 180 + 4 + 10 = 194."),
    ]


def add_day_limits(m, inst, lost):
    """Shrink each plant-day's line hours in an existing LP. lost: {(plant, day): hours}."""
    for (p, t), hours in lost.items():
        if hours:
            con = m.capacity[p, t]
            con.set_value(pyo.inequality(None, con.body, pyo.value(con.upper) - hours))


def enumerate_changeover(inst, setup):
    """Best cost over every physically possible schedule, one LP per schedule. No binaries, no flow row."""
    day_choices = [(0, 0), (1, 0), (1, 1)]  # (leave, come back), from the physical rule
    plans = list(itertools.product(day_choices, repeat=len(inst.periods)))
    best = float("inf")
    count = 0
    for per_plant in itertools.product(plans, repeat=len(inst.plants)):
        count += 1
        m = lp_model.build_model(inst)
        lost, extra = {}, 0.0
        for p, plan in zip(inst.plants, per_plant):
            state = setup.initial_setup[p]
            for t, (leave, back) in zip(inst.periods, plan):
                other = next(f for f in inst.families if f != state)
                end, allowed = walk_day(state, other, leave, back)
                lost[p, t] = leave * setup.changeover_hours[p, state, other] + back * setup.changeover_hours[p, other, state]
                extra += leave * setup.changeover_cost[p, state, other] + back * setup.changeover_cost[p, other, state]
                for f in inst.families:
                    if f not in allowed:
                        m.make[p, f, t].fix(0.0)
                state = end
        if extra >= best:
            continue
        add_day_limits(m, inst, lost)
        report = solve_lp(m)
        if report.is_optimal:
            best = min(best, report.objective + extra)
    return best, count


def enumerate_setup(inst, setup):
    """Best cost over every choice of setup days, one LP per choice."""
    keys = [(p, f, t) for p in inst.plants for f in inst.families for t in inst.periods]
    best = float("inf")
    count = 0
    for choice in itertools.product((0, 1), repeat=len(keys)):
        count += 1
        extra = sum(setup.setup_cost[p, f] * on for (p, f, t), on in zip(keys, choice))
        if extra >= best:
            continue
        m = lp_model.build_model(inst)
        lost = {(p, t): 0.0 for p in inst.plants for t in inst.periods}
        for (p, f, t), on in zip(keys, choice):
            lost[p, t] += setup.setup_hours[p, f] * on
            if not on:
                m.make[p, f, t].fix(0.0)
        add_day_limits(m, inst, lost)
        report = solve_lp(m)
        if report.is_optimal:
            best = min(best, report.objective + extra)
    return best, count


def logic_table():
    """Try every one-day combination in the real 4b model, and compare with the physical rule.

    Each row fixes the start state, both changeovers and the end state, then asks whether the
    model allows it, and whether it allows one case of each family to be made.
    """
    from . import model as milp_model
    from .solver import solve as solve_milp

    def allowed(start, q_ab, q_ba, end_a, end_b, make=None):
        inst = tiny_instance(1, {})
        m = milp_model.build(inst, tiny_setup(start=start), CHANGEOVER, m_kind="capacity")
        m.changeover["P", A, B, 1].fix(q_ab)
        m.changeover["P", B, A, 1].fix(q_ba)
        m.line_state["P", A, 2].fix(end_a)
        m.line_state["P", B, 2].fix(end_b)
        if make:
            m.make["P", make, 1].fix(1.0)
        return solve_milp(m, gap=0).has_solution

    rows = []
    for start, q_ab, q_ba, (end_a, end_b) in itertools.product((A, B), (0, 1), (0, 1), ((1, 0), (0, 1), (1, 1), (0, 0))):
        other = B if start == A else A
        leave, back = (q_ab, q_ba) if start == A else (q_ba, q_ab)
        day = walk_day(start, other, leave, back)
        end = {A: end_a, B: end_b}
        expected = day is not None and end_a + end_b == 1 and end[day[0]] == 1
        row = {"start": start, "A to B": q_ab, "B to A": q_ba, "end on A": end_a, "end on B": end_b,
               "Physical rule": "allowed" if expected else "impossible", "Model": "allowed" if allowed(start, q_ab, q_ba, end_a, end_b) else "impossible"}
        for family in (A, B):
            may_run = expected and family in day[1]
            model_runs = allowed(start, q_ab, q_ba, end_a, end_b, family) if expected else False
            row[f"rule: make {family}"] = "yes" if may_run else "no"
            row[f"model: make {family}"] = "yes" if model_runs else "no"
        row["Match"] = "Yes" if row["Physical rule"] == row["Model"] and all(row[f"rule: make {g}"] == row[f"model: make {g}"] for g in (A, B)) else "NO"
        rows.append(row)
    return rows


def random_instances(seed=20261107, count=6):
    """Small instances with varied numbers, for enumeration. Fixed seed."""
    import random

    rng = random.Random(seed)
    cases = []
    for i in range(count):
        horizon = rng.choice([4, 5])
        demand = {(f, t): rng.choice([0, 0, 5, 10, 15, 25]) for f in (A, B) for t in range(3, horizon + 1)}
        capacity = rng.choice([12.0, 20.0, 30.0])
        overtime = rng.random() < 0.5
        inst = tiny_instance(horizon, demand, capacity=capacity, penalty=rng.choice([20.0, 100.0]), overtime=overtime, h_plant=rng.choice([0.5, 1.0, 3.0]), h_dc=rng.choice([1.0, 2.0]))
        setup = tiny_setup(
            setup_cost=rng.choice([3.0, 10.0, 40.0]), setup_hours=rng.choice([0.0, 1.0]),
            ab_cost=rng.choice([2.0, 8.0, 30.0]), ba_cost=rng.choice([5.0, 20.0, 60.0]),
            ab_hours=rng.choice([0.5, 2.0]), ba_hours=rng.choice([1.0, 4.0]), start=rng.choice([A, B]),
        )
        cases.append((f"Random {i + 1}: {horizon} days, capacity {capacity:g}, overtime {'on' if overtime else 'off'}", inst, setup))
    return cases


__all__ = ["Example", "all_examples", "enumerate_changeover", "enumerate_setup", "random_instances", "replace", "tiny_instance", "tiny_setup", "A", "B"]
