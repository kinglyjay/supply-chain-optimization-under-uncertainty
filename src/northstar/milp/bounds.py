"""Production upper bounds: the M in x <= M * (setup indicator). See docs/milp_formulation.md, section 6.

Two separate limits apply, and M is the smaller:

capacity limit   no more than the line can make in a day, with all overtime, after any
                 changeover into the family: (H + O - changeover hours) / hours per case.
need limit       no more than can still be useful: demand this batch can physically reach,
                 plus ending-stock targets it can reach.

The need limit removes no optimal plan: any case beyond it can only end up as stock above
target on day 21, so deleting it (and its transport and holding) never raises cost.
"""
LOOSE_M = 100_000.0  # about 1.5 times total demand: deliberately arbitrary, for comparison only


def earliest_arrival(inst, plant):
    """Fewest days for a case to travel from a plant to each node."""
    days = {plant: 0}
    changed = True
    while changed:
        changed = False
        for lane in inst.lanes.values():
            if lane.origin in days and days[lane.origin] + lane.lead_time < days.get(lane.dest, 10**9):
                days[lane.dest] = days[lane.origin] + lane.lead_time
                changed = True
    return days


def need_limit(inst, plant, family, day, reach=None):
    """Most cases of a batch made on this day that can ever serve a purpose."""
    reach = earliest_arrival(inst, plant) if reach is None else reach
    # With late delivery, a case arriving on day a can still serve demand due up to `grace` days before a.
    grace = inst.late.grace if (inst.options.late_delivery and inst.late is not None) else 0
    total = 0.0
    for k in inst.markets:
        if k in reach:
            total += sum(inst.demand[k, family, t] for t in inst.periods if t >= day + reach[k] - grace)
    if inst.options.ending_stock:
        total += sum(inst.ending_stock.get((n, family), 0.0) for n in inst.stock_nodes if n in reach and day + reach[n] <= inst.horizon)
    return total


def capacity_limit(inst, plant, family, hours_lost=0.0):
    available = inst.line_hours[plant] + (inst.overtime_cap[plant] if inst.options.overtime else 0.0) - hours_lost
    return max(available, 0.0) / inst.hours_per_case[plant, family]


def upper_bound(inst, plant, family, day, hours_lost=0.0, kind="tight", reach=None):
    """kind: 'tight' = both limits; 'capacity' = capacity limit only; 'loose' = an arbitrary constant."""
    if kind == "loose":
        return LOOSE_M
    limit = capacity_limit(inst, plant, family, hours_lost)
    return limit if kind == "capacity" else min(limit, need_limit(inst, plant, family, day, reach))
