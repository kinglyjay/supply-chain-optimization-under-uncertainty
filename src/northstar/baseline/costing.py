"""Costing module: price a simulated baseline plan, and package it for the existing validators.

Two cost bases, because the baseline uses whole trucks and the models so far don't:

per-case    exactly the 4b objective: production, holding, transport at cost per case (trip cost
            spread over a full truck), lost sales, overtime and changeovers. Comparable with 4b now.
whole-truck the baseline's own bill: handling per case plus the full trip cost of every scheduled
            truck, full or not. Provisional until Week 9 re-costs both on one basis.
"""
from northstar.lp import results as lp_results
from northstar.milp.results import MILPSolution

STATUS = "simulated"


def changeover_cost(setup, moves):
    return sum(setup.changeover_cost[p, f, g] * on for (p, f, g, t), on in moves.items())


def as_solution(inst, setup, sim):
    """The simulated plan as an MILP-style solution, so northstar.milp.validation can check it."""
    T, F = inst.periods, inst.families
    make = {(r.node_id, r.product_id, r.day): r.cases for r in sim.production.itertuples()}
    stock = {(r.node_id, r.product_id, r.day): r.cases for r in sim.inventory.itertuples()}
    costs = {
        "production": sum(inst.unit_cost[p, f] * make[p, f, t] for p in inst.plants for f in F for t in T),
        "holding": sum(inst.holding_cost[n, f] * stock[n, f, t] for n in inst.stock_nodes for f in F for t in T),
        "transport": sum(inst.lanes[r.lane_id].unit_cost * r.cases for r in sim.shipments.itertuples()),
        "shortage": sum(inst.shortage_penalty[r.node_id, r.product_id] * r.shortage for r in sim.shortages.itertuples()),
        "overtime": sum(inst.overtime_cost[r.node_id] * r.hours for r in sim.overtime.itertuples()),
    }
    lp_part = sum(costs.values())
    block = changeover_cost(setup, sim.moves)
    base = lp_results.Solution(sim.production, sim.shipments, sim.inventory, sim.shortages, sim.overtime, {**costs, "setup or changeover": block}, lp_part, STATUS)
    return MILPSolution("changeover", base, lp_part + block, block, {}, dict(sim.state), dict(sim.moves))


def whole_truck_cost(sol, sim, handling, trip_cost):
    """The baseline's own bill. handling: lane -> CU per case; trip_cost: lane -> CU per trip."""
    c = sol.base.costs
    transport = sum(handling[r.lane_id] * r.cases for r in sim.shipments.itertuples()) + sum(trip_cost[lane] * n for lane, n in sim.trips.items())
    parts = {"production": c["production"], "holding": c["holding"], "transport": transport, "shortage": c["shortage"], "overtime": c["overtime"], "setup or changeover": c["setup or changeover"]}
    return sum(parts.values()), parts
