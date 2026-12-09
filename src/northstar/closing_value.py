"""Closing-stock value: what the stock left on the last day is worth. Reporting only.

Owner's decision, 2026-11-07: every plan reports this as its own line, by the same rule, next to its
operating cost and never replacing it. It is never part of an optimization objective: the Layer 4
production bounds are proven only when leftover stock earns nothing (docs/milp_formulation.md, section 6).

Rule (M14): a case is worth the cheapest cost to make it and move it to where it sits.
    at a plant   its unit production cost there
    at a DC      the cheapest plant's unit cost + that plant-to-DC lane's cost per case
    at a market  the cheapest such DC value + that DC-to-market lane's cost per case
So stock stranded upstream is worth less than the same stock at a market. Holding cost already paid
isn't added back: it's a cost of having held the stock, not value in it.
"""


def unit_values(inst):
    """(node, family) -> CU per case."""
    values = {}
    for f in inst.families:
        for p in inst.plants:
            values[p, f] = inst.unit_cost[p, f]
        for d in inst.dcs:
            options = [values[lane.origin, f] + lane.unit_cost for a, lane in inst.lanes.items() if lane.dest == d and lane.origin in inst.plants]
            values[d, f] = min(options)
        for m in inst.markets:
            options = [values[lane.origin, f] + lane.unit_cost for a, lane in inst.lanes.items() if lane.dest == m and lane.origin in inst.dcs]
            values[m, f] = min(options)
    return values


def evaluate(inst, inventory):
    """Value of last-day stock, plus how it compares with the ending targets.

    inventory: a frame with node_id, product_id, day, cases (the standard results table).
    """
    last = inventory[inventory["day"] == inst.horizon]
    worth = unit_values(inst)
    value = surplus = shortfall = 0.0
    for r in last.itertuples():
        cases = max(float(r.cases), 0.0)
        value += worth[r.node_id, r.product_id] * cases
        target = inst.ending_stock.get((r.node_id, r.product_id), 0.0)  # the day-22 targets, compared for every plan
        surplus += max(cases - target, 0.0)
        shortfall += max(target - cases, 0.0)
    return {"closing_stock_value": value, "ending_surplus_cases": surplus, "ending_shortfall_cases": shortfall}
