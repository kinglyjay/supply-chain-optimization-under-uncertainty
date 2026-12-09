"""The day-by-day simulator: carry out a plan's decisions under what really happens, and keep the accounts.

Each simulated day, for every policy, in this order:
    1. shipments due today arrive at DCs and markets
    2. plants produce: the plan's quantities, scaled down if an outage removes hours (R4); a line whose
       real setup differs from the plan's starting setup pays a changeover to align (one-shot only)
    3. plants and DCs ship the plan's quantities, limited to stock on hand, shared in proportion (R4)
    4. markets serve customers from stock, oldest orders first: backlog within its 3-day grace period, then
       today's realized demand; what can't be served waits (late delivery) and is lost once 3 days late
    5. end-of-day stock is held; trucks still out on the road count against the fleet; extra trucks
       beyond the fleet are premium trucks
Costs use the same prices as every model, so all three policies are scored on one basis. After day 21,
shipments still on the road serve the remaining backlog for up to 3 more days; whatever is left is lost.
"""
import math
from dataclasses import dataclass, field

EPS = 1e-9

COST_KEYS = ("production", "changeover", "labor", "overtime", "handling", "trips", "premium", "holding", "late", "churn", "lost_sales")


@dataclass
class Ledger:
    """What a policy actually did and paid, day by day."""

    days: list = field(default_factory=list)  # one dict per day
    plan_changes: list = field(default_factory=list)  # (day, cases changed in tomorrow's production, changeovers changed)
    solves: list = field(default_factory=list)  # (day, status, objective, gap, seconds)
    notes: list = field(default_factory=list)


def _day_record(tau):
    return {"day": tau, **{k: 0.0 for k in COST_KEYS}, "demand": 0.0, "on_time": 0.0, "late_cases": 0.0, "lost_cases": 0.0, "changeovers": 0, "overtime_hours": 0.0,
            "cases_shipped": 0.0, "trips_sent": 0, "premium_trucks": 0, "stock_cases": 0.0, "production_cases": 0.0}


def serve_markets(inst, stock, backlog, demand_today, tau, rec, allow_late=True):
    """Serve customers from market stock, oldest first. Returns the new backlog. Updates stock and the record."""
    G = inst.late.grace
    clv = inst.late.clv
    new_backlog = []
    for k in inst.markets:
        for f in inst.families:
            avail = stock[k, f]
            owed = sorted((b for b in backlog if b[0] == k and b[1] == f), key=lambda b: b[2])
            for _, _, due, cases in owed:
                age = tau - due
                give = min(avail, cases)
                if give > EPS:
                    rec["late"] += inst.late.penalty[age] * give
                    rec["churn"] += inst.late.churn[age] * clv[k, f] * give
                    rec["late_cases"] += give
                    avail -= give
                left = cases - give
                if left > EPS:
                    if age >= G:  # 3 days late and still not served: lost
                        rec["lost_cases"] += left
                        rec["lost_sales"] += inst.shortage_penalty[k, f] * left
                    else:
                        new_backlog.append([k, f, due, left])
            d = demand_today.get((k, f), 0.0)
            rec["demand"] += d
            give = min(avail, d)
            rec["on_time"] += give
            avail -= give
            left = d - give
            if left > EPS:
                if allow_late and G > 0:
                    new_backlog.append([k, f, tau, left])
                else:
                    rec["lost_cases"] += left
                    rec["lost_sales"] += inst.shortage_penalty[k, f] * left
            stock[k, f] = avail
    return new_backlog


def execute_day(inst, setup, res, state, plan, demand_today, frac_today):
    """Carry out one day of a plan from `state`. Returns (new state, record). Imports State lazily to avoid a cycle."""
    from .window import State

    tau = state.day
    F, P = inst.families, inst.plants
    rec = _day_record(tau)
    stock = dict(state.stock)
    pipeline = []
    for item in state.pipeline:
        lane, f, sent, arrive, cases = item
        if arrive == tau:
            stock[inst.lanes[lane].dest, f] += cases
        else:
            pipeline.append(item)

    # 2. Production.
    line = dict(state.line)
    for p in P:
        fr = frac_today[p]
        planned = {f: plan["make"].get((p, f), 0.0) for f in F}
        co_hours = sum(setup.changeover_hours[p, f, g] * n for (q, f, g), n in plan["changeovers"].items() if q == p)
        need = sum(inst.hours_per_case[p, f] * planned[f] for f in F) + co_hours
        cap = fr * (inst.line_hours[p] + plan["overtime"].get(p, 0.0))
        scale = 0.0 if fr <= 0 else (1.0 if need <= cap + EPS else cap / need)
        made = {f: planned[f] * scale for f in F}
        if scale > 0 and sum(planned.values()) > EPS:
            start = plan["start_state"][p]
            if line[p] != start:  # the real setup differs from the plan's (a missed changeover): align it
                rec["changeover"] += setup.changeover_cost[p, line[p], start]
                rec["changeovers"] += 1
            for (q, f, g), n in plan["changeovers"].items():
                if q == p and n:
                    rec["changeover"] += setup.changeover_cost[p, f, g] * n
                    rec["changeovers"] += n
            line[p] = plan["end_state"][p]
        hours_run = sum(inst.hours_per_case[p, f] * made[f] for f in F) + (co_hours if scale > 0 else 0.0)
        ot = min(plan["overtime"].get(p, 0.0), max(0.0, hours_run - fr * inst.line_hours[p])) if fr > 0 else 0.0
        rec["overtime_hours"] += ot
        rec["overtime"] += inst.overtime_cost[p] * ot
        for f in F:
            stock[p, f] += made[f]
            rec["production"] += inst.unit_cost[p, f] * made[f]
            rec["production_cases"] += made[f]
        rec["labor"] += sum(res.regular_rate[p] * res.shift_hours[p, k] * n for (q, k), n in plan["workers"].items() if q == p)

    # 3. Shipments, plants then DCs, limited to stock on hand and shared in proportion.
    sent = {}
    for origin in [*P, *inst.dcs]:
        for f in F:
            want = {a: plan["ship"].get((a, f), 0.0) for a in inst.outbound(origin) if plan["ship"].get((a, f), 0.0) > EPS}
            total = sum(want.values())
            if total <= EPS:
                continue
            factor = min(1.0, stock[origin, f] / total) if total > 0 else 0.0
            for a, c in want.items():
                q = c * factor
                if q > EPS:
                    sent[a, f] = q
                    stock[origin, f] -= q
    trucks_out = list(state.trucks_out)
    lanes_used = {a for a, _ in sent}
    for a in lanes_used:
        cases = sum(q for (b, f), q in sent.items() if b == a)
        trips = math.ceil(cases / res.truck_capacity - 1e-9)  # whole trucks for what is actually sent
        rec["trips"] += res.trip_cost[a] * trips
        rec["trips_sent"] += trips
        rec["cases_shipped"] += cases
        rec["handling"] += res.handling[a] * cases
        trucks_out.append((a, tau, trips))
    for (a, f), q in sent.items():
        pipeline.append((a, f, tau, tau + inst.lanes[a].lead_time, q))
    on_road = sum(n for a, s, n in trucks_out if s <= tau <= s + 2 * inst.lanes[a].lead_time - 1)
    premium = max(0, on_road - res.fleet_size)
    rec["premium_trucks"] = premium
    rec["premium"] += res.premium_cost * premium

    # 4. Customers.
    backlog = serve_markets(inst, stock, state.backlog, demand_today, tau, rec)

    # 5. Holding.
    for (n, f), c in stock.items():
        rec["holding"] += inst.holding_cost.get((n, f), 0.0) * c
        rec["stock_cases"] += c
    trucks_out = [(a, s, n) for a, s, n in trucks_out if s + 2 * inst.lanes[a].lead_time - 1 >= tau + 1]
    return State(tau + 1, stock, pipeline, line, trucks_out, backlog, state.known_outages), rec


def finish(inst, state, ledger):
    """After day 21: shipments still on the road serve the remaining backlog for up to 3 days, then it's lost."""
    G = inst.late.grace
    stock, backlog, pipeline = dict(state.stock), [list(b) for b in state.backlog], list(state.pipeline)
    for tau in range(inst.horizon + 1, inst.horizon + G + 1):
        rec = _day_record(tau)
        for lane, f, sent, arrive, cases in pipeline:
            if arrive == tau:
                stock[inst.lanes[lane].dest, f] += cases
        backlog = serve_markets(inst, stock, backlog, {}, tau, rec)
        ledger.days.append(rec)
    rec = _day_record(inst.horizon + G + 1)
    for k, f, due, cases in backlog:
        rec["lost_cases"] += cases
        rec["lost_sales"] += inst.shortage_penalty[k, f] * cases
    ledger.days.append(rec)
    return stock


def initial_state(inst, setup):
    from .window import State

    pipeline = [(lane, f, 0, arrive, c) for (lane, f, arrive), c in inst.initial_pipeline.items() if c > EPS]
    stock = {(n, f): inst.initial_inventory.get((n, f), 0.0) for n in inst.stock_nodes for f in inst.families}
    return State(1, stock, pipeline, dict(setup.initial_setup), [], [], [])


def summarize(ledger, inst, label, truck_capacity):
    """The performance measures the brief asks for, from a policy's ledger."""
    days = [d for d in ledger.days]
    within = [d for d in days if d["day"] <= inst.horizon]
    tot = {k: sum(d[k] for d in days) for k in COST_KEYS}
    demand = sum(d["demand"] for d in days)
    lost = sum(d["lost_cases"] for d in days)
    trips = sum(d["trips_sent"] for d in within)
    shipped = sum(d["cases_shipped"] for d in within)
    operating = sum(tot[k] for k in ("production", "changeover", "labor", "overtime", "handling", "trips", "premium", "holding"))
    service = tot["late"] + tot["churn"] + tot["lost_sales"]
    return {
        "Policy": label, "Total realized cost": operating + service, "Operating cost": operating,
        "Production cost": tot["production"], "Changeover cost": tot["changeover"], "Labor cost": tot["labor"] + tot["overtime"],
        "Regular labor": tot["labor"], "Overtime cost": tot["overtime"],
        "Transportation cost": tot["handling"] + tot["trips"] + tot["premium"], "Trip cost": tot["trips"], "Premium truck cost": tot["premium"],
        "Holding cost": tot["holding"], "Shortage cost": service, "Late-delivery cost": tot["late"], "Churn cost": tot["churn"], "Lost-sales cost": tot["lost_sales"],
        "Demand": demand, "Lost sales (cases)": lost, "Late cases": sum(d["late_cases"] for d in days),
        "Fill rate (eventual)": 1 - lost / demand if demand else 1.0, "Fill rate (on time)": sum(d["on_time"] for d in days) / demand if demand else 1.0,
        "Average inventory (cases)": sum(d["stock_cases"] for d in within) / len(within) if within else 0.0,
        "Setups (changeovers)": sum(d["changeovers"] for d in within), "Overtime hours": sum(d["overtime_hours"] for d in within),
        "Truck utilization": shipped / (trips * truck_capacity) if trips else 0.0, "Trips": trips, "Premium truck-days": sum(d["premium_trucks"] for d in within),
        "Plan changes (cases)": sum(c for _, c, _ in ledger.plan_changes), "Plan changes (changeovers)": sum(n for _, _, n in ledger.plan_changes),
        "Solves": len(ledger.solves), "Solver seconds": sum(s[4] for s in ledger.solves),
        "Largest solver gap": max((s[3] for s in ledger.solves if s[3] is not None), default=None),
    }
