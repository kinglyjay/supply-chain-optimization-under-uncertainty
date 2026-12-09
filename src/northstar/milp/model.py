"""Formulation module: Layer 4 as an extension of the validated LP. See docs/milp_formulation.md.

The LP is built first by northstar.lp.model.build_model and is not edited, so every balance,
storage, dock, fill-rate and ending-stock constraint is the same object the LP uses. This
module adds only the setup block, and restates the line-hours row to include lost time.

SETUP (4a)       A yes/no per plant, family and day. Stateless: yesterday doesn't matter, the
                 order within a day doesn't matter, and every production day pays again.
CHANGEOVER (4b)  The line has a state. w says what it is set up for at the start of each day.
                 q says it switched from f to g during the day. Staying set up is free. Cost
                 and time depend on direction.
"""
import pyomo.environ as pyo

from northstar.lp.model import build_model

from . import bounds

SETUP = "setup"
CHANGEOVER = "changeover"


def _restate_capacity(m, inst, lost_hours):
    """Line hours for making goods, plus hours lost to setups, must fit in hours plus overtime."""
    m.del_component(m.capacity)

    def rule(m, p, t):
        made = sum(inst.hours_per_case[p, f] * m.make[p, f, t] for f in inst.families)
        extra = m.overtime[p, t] if inst.options.overtime else 0.0
        return made + lost_hours(p, t) <= inst.line_hours[p] + extra

    m.capacity = pyo.Constraint(inst.plants, inst.periods, rule=rule)


def _set_objective(m, setup_cost_expr):
    m.del_component(m.total_cost)
    m.cost_setup = pyo.Expression(expr=setup_cost_expr)
    m.total_cost = pyo.Objective(
        expr=m.cost_production + m.cost_holding + m.cost_transport + m.cost_shortage + m.cost_overtime + m.cost_late + m.cost_churn + m.cost_setup,
        sense=pyo.minimize,
    )


def build_setup_model(inst, setup, m_kind="tight"):
    """Layer 4a: simple setup indicators."""
    m = build_model(inst)
    m.name = "NorthStar_Layer4a_Setups"
    P, F, T = inst.plants, inst.families, inst.periods
    m.setup = pyo.Var(P, F, T, domain=pyo.Binary)  # z: family f runs at plant p on day t
    reach = {p: bounds.earliest_arrival(inst, p) for p in P}
    m.big_m = {(p, f, t): bounds.upper_bound(inst, p, f, t, setup.setup_hours[p, f], m_kind, reach[p]) for p in P for f in F for t in T}

    m.link_production = pyo.Constraint(P, F, T, rule=lambda m, p, f, t: m.make[p, f, t] <= m.big_m[p, f, t] * m.setup[p, f, t])
    if any(h > 0 for h in setup.setup_hours.values()):
        _restate_capacity(m, inst, lambda p, t: sum(setup.setup_hours[p, f] * m.setup[p, f, t] for f in F))
    _set_objective(m, sum(setup.setup_cost[p, f] * m.setup[p, f, t] for p in P for f in F for t in T))
    return m


def build_changeover_model(inst, setup, m_kind="tight"):
    """Layer 4b: line state with sequence-dependent changeovers."""
    P, F, T = inst.plants, inst.families, inst.periods
    if len(F) != 2:
        raise ValueError("This block is proved correct for exactly 2 families (ruling A5). With 3 or more, changeover cycles need subtour elimination.")
    m = build_model(inst)
    m.name = "NorthStar_Layer4b_Changeovers"
    state_days = [*T, inst.horizon + 1]  # day 22 is the state left for after the horizon
    moves = [(f, g) for f in F for g in F if f != g]

    m.line_state = pyo.Var(P, F, state_days, domain=pyo.Binary)  # w: set up for f at the start of day t
    m.changeover = pyo.Var(P, moves, T, domain=pyo.Binary)  # q: switches f to g during day t

    # Initial setup: the state on day 1 is given, not chosen.
    m.initial_state = pyo.Constraint(P, F, rule=lambda m, p, f: m.line_state[p, f, 1] == (1 if setup.initial_setup[p] == f else 0))

    # Exactly one family at the start of every day. A line can't be set up for both, or neither.
    m.one_state = pyo.Constraint(P, state_days, rule=lambda m, p, t: sum(m.line_state[p, f, t] for f in F) == 1)

    # State flow: start in f or switch into f; then either end in f or switch out of f.
    def flow(m, p, f, t):
        into = sum(m.changeover[p, g, f, t] for g in F if g != f)
        out = sum(m.changeover[p, f, g, t] for g in F if g != f)
        return m.line_state[p, f, t] + into == m.line_state[p, f, t + 1] + out

    m.state_flow = pyo.Constraint(P, F, T, rule=flow)

    # Production needs an active setup: the day's start state, or a changeover into the family.
    # A changeover into f has lost its hours already, so its coefficient is smaller.
    reach = {p: bounds.earliest_arrival(inst, p) for p in P}
    m.big_m = {(p, f, t): bounds.upper_bound(inst, p, f, t, 0.0, m_kind, reach[p]) for p in P for f in F for t in T}
    m.big_m_in = {(p, g, f, t): bounds.upper_bound(inst, p, f, t, setup.changeover_hours[p, g, f], m_kind, reach[p]) for p in P for g, f in moves for t in T}

    def link(m, p, f, t):
        return m.make[p, f, t] <= m.big_m[p, f, t] * m.line_state[p, f, t] + sum(m.big_m_in[p, g, f, t] * m.changeover[p, g, f, t] for g in F if g != f)

    m.link_production = pyo.Constraint(P, F, T, rule=link)

    # Line hours include changeover time, which overtime may also cover.
    _restate_capacity(m, inst, lambda p, t: sum(setup.changeover_hours[p, f, g] * m.changeover[p, f, g, t] for f, g in moves))
    _set_objective(m, sum(setup.changeover_cost[p, f, g] * m.changeover[p, f, g, t] for p in P for f, g in moves for t in T))
    return m


def build(inst, setup, mode, m_kind="tight"):
    if mode == SETUP:
        return build_setup_model(inst, setup, m_kind)
    if mode == CHANGEOVER:
        return build_changeover_model(inst, setup, m_kind)
    raise ValueError(f"Unknown mode: {mode}")
