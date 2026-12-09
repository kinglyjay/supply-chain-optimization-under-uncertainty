"""Small hand-calculable examples, each with an answer worked out by hand before solving.

All use one plant P, one DC D, one market M and one family F.
    lanes: P-D (L = 1, cost 1 per case), D-M (L = 1, cost 2 per case)
    production: 1 line hour per case, cost 3 per case
Written workings are in docs/lp_formulation.md, section 8.
"""
from dataclasses import dataclass

from .data import Lane, LPInstance, LPOptions


@dataclass
class Example:
    name: str
    instance: LPInstance
    expected_status: str
    expected_objective: float | None
    expected_values: dict  # ('make'|'ship'|'stock'|'short', key tuple) -> value
    lesson: str


def _instance(horizon, demand, capacity=100.0, penalty=100.0, beta=0.0, h_plant=1.0, h_dc=2.0, initial_plant=0.0, initial_dc=0.0, pipeline=None,
              h_market=0.0, initial_market=0.0, options=LPOptions(), ending=None, overtime_cost=5.0, overtime_cap=10.0, market_dock=1000.0):
    full_demand = {("M", "F", t): demand.get(t, 0.0) for t in range(1, horizon + 1)}
    return LPInstance(
        periods=list(range(1, horizon + 1)),
        plants=["P"], dcs=["D"], markets=["M"], families=["F"],
        lanes={"P-D": Lane("P", "D", 1, 1.0), "D-M": Lane("D", "M", 1, 2.0)},
        hours_per_case={("P", "F"): 1.0}, unit_cost={("P", "F"): 3.0}, line_hours={"P": capacity},
        holding_cost={("P", "F"): h_plant, ("D", "F"): h_dc, ("M", "F"): h_market},
        initial_inventory={("P", "F"): initial_plant, ("D", "F"): initial_dc, ("M", "F"): initial_market},
        storage={"P": 1000.0, "D": 1000.0, "M": 1000.0},
        demand=full_demand, shortage_penalty={("M", "F"): penalty}, fill_rate={"M": beta},
        initial_pipeline=pipeline or {},
        dock={"P": 1000.0, "D": 1000.0, "M": market_dock},
        overtime_cap={"P": overtime_cap}, overtime_cost={"P": overtime_cost},
        ending_stock=ending or {},
        options=options,
    )


def all_examples():
    return [
        Example(
            "E1 lead times force a shortage",
            _instance(4, {3: 10, 4: 20}, capacity=10, beta=0.5),
            "optimal", 1120.0,
            {("make", ("P", "F", 1)): 10, ("make", ("P", "F", 2)): 10, ("make", ("P", "F", 3)): 0, ("short", ("M", "F", 4)): 10},
            "Goods made on day 3 can't reach the market by day 4, so 10 cases are lost despite spare capacity.",
        ),
        Example(
            "E2 stock waits at the cheaper location",
            _instance(4, {4: 20}, capacity=10, h_plant=1, h_dc=2),
            "optimal", 130.0,
            {("stock", ("P", "F", 1)): 10, ("stock", ("D", "F", 2)): 0, ("short", ("M", "F", 4)): 0},
            "The day 1 batch must wait one day and waits at the plant, where holding is cheaper.",
        ),
        Example(
            "E3a no fill-rate target: lose all sales",
            _instance(3, {3: 10}, penalty=1, beta=0.0),
            "optimal", 10.0,
            {("short", ("M", "F", 3)): 10},
            "Serving costs 6 per case and the penalty is 1, so the cheapest choice is to serve nobody.",
        ),
        Example(
            "E3b fill-rate target binds",
            _instance(3, {3: 10}, penalty=1, beta=0.8),
            "optimal", 50.0,
            {("short", ("M", "F", 3)): 2, ("make", ("P", "F", 1)): 8},
            "An 80% target forces 8 cases to be served, leaving only 2 lost.",
        ),
        Example(
            "E4 opening pipeline and opening stock",
            _instance(2, {1: 5, 2: 4}, initial_dc=4, pipeline={("D-M", "F", 1): 5}),
            "optimal", 8.0,
            {("short", ("M", "F", 1)): 0, ("short", ("M", "F", 2)): 0, ("make", ("P", "F", 1)): 0, ("ship", ("D-M", "F", 1)): 4},
            "Day 1 is served by the pipeline, whose cost is already paid; day 2 by opening DC stock.",
        ),
        Example(
            "E5 empty pipeline makes day 1 impossible",
            _instance(2, {1: 10}, beta=0.95),
            "infeasible", None,
            {},
            "Nothing can reach the market on day 1, so a 95% target can't be met. Mirrors San Francisco in the real data.",
        ),
        Example(
            "E6 in-transit stock pays no holding cost",
            _instance(2, {}, h_plant=10, h_dc=2, initial_plant=5),
            "optimal", 15.0,
            {("ship", ("P-D", "F", 1)): 5, ("stock", ("D", "F", 2)): 5, ("stock", ("P", "F", 1)): 0},
            "Shipping on day 1 avoids that day's holding cost entirely. Shows a real feature of this formulation.",
        ),
        Example(
            "E7 ending stock must be built",
            _instance(2, {}, ending={("D", "F"): 5}, options=LPOptions(ending_stock=True)),
            "optimal", 30.0,
            {("make", ("P", "F", 1)): 5, ("stock", ("D", "F", 2)): 5},
            "With no demand at all, 5 cases are still made and moved, purely to meet the day 2 stock target.",
        ),
        Example(
            "E8 opening market stock serves day 1",
            _instance(2, {1: 5, 2: 2}, initial_market=7, h_market=1, options=LPOptions(market_stock=True)),
            "optimal", 2.0,
            {("stock", ("M", "F", 1)): 2, ("short", ("M", "F", 1)): 0, ("short", ("M", "F", 2)): 0},
            "Day 1 is served from the shelf, with no shipment possible. The remaining 2 cases wait one night.",
        ),
        Example(
            "E9 overtime is cheaper than lost sales",
            _instance(3, {3: 15}, capacity=10, options=LPOptions(overtime=True)),
            "optimal", 115.0,
            {("make", ("P", "F", 1)): 15, ("overtime", ("P", 1)): 5},
            "Only day 1 production reaches the market by day 3, so 5 overtime hours are worth paying for.",
        ),
        Example(
            "E10 a dock limit caps what can arrive",
            _instance(3, {3: 10}, market_dock=6, options=LPOptions(dock=True)),
            "optimal", 436.0,
            {("short", ("M", "F", 3)): 4},
            "The market can only receive 6 cases a day, so 4 are lost even though supply is plentiful.",
        ),
    ]
