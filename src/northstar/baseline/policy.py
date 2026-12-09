"""Simulation module: the siloed baseline, played out day by day. See docs/baseline.md.

Three teams, each with its own rule, chosen by the owner on 2026-11-07:

FACTORIES   make what their DC ordered, switching products when needed, up to capacity.
SITES       markets and DCs use a reorder point: when stock, counting goods on the way and
            orders not yet delivered, falls to the reorder point, order back up to a target.
TRANSPORT   every lane in use runs a fixed number of trucks each day, paid whether full or not.
            Whatever doesn't fit waits for the next day.

Nothing here looks ahead or coordinates across teams. Each day runs in this order:
    1. Arrivals land at DCs and markets.
    2. Markets serve demand from stock. Demand they can't serve is lost.
    3. Markets review stock and order from their DC.
    4. DCs ship what they can of outstanding market orders, within truck and dock limits.
    5. DCs review stock and order from their plant.
    6. Plants make what is still owed to their DC, within line hours, overtime and changeovers.
    7. Plants ship what they can of outstanding DC orders, within truck and dock limits.
    8. End-of-day stock is recorded.
"""
import math
from dataclasses import dataclass, field

import pandas as pd

EPS = 1e-9


@dataclass(frozen=True)
class PolicySettings:
    """Provisional defaults W1-W8, listed in docs/baseline.md."""

    order_days_market: float = 2.0  # W3: an order brings stock up to the reorder point plus this many days of mean demand
    order_days_dc: float = 2.0
    review_days: int = 1  # W2: stock is reviewed every day, so the reorder point covers lead time plus one day
    use_overtime: bool = True  # W5: factories use overtime, up to its cap, to meet orders
    truck_capacity: float = 1000.0


@dataclass
class Network:
    market_lane: dict  # market -> lane from its supplying DC
    dc_lane: dict  # DC -> lane from its supplying plant
    trucks: dict  # lane -> trucks run each day


def _closest_inbound(inst, node, miles):
    """Supplier choice: shortest lead time, then fewest road miles (W1)."""
    lanes = inst.inbound(node)
    return min(lanes, key=lambda a: (inst.lanes[a].lead_time, miles.get(a, 0.0), a))


def mean_forecast(inst, market, family):
    return sum(inst.demand[market, family, t] for t in inst.periods) / len(inst.periods)


def build_network(inst, miles, truck_capacity=1000.0):
    """Assign suppliers and size the fixed truck schedule to each lane's mean daily flow (W4)."""
    market_lane = {k: _closest_inbound(inst, k, miles) for k in inst.markets}
    used_dcs = sorted({inst.lanes[a].origin for a in market_lane.values()})
    dc_lane = {d: _closest_inbound(inst, d, miles) for d in used_dcs}
    flow = {}
    for k, lane in market_lane.items():
        flow[lane] = sum(mean_forecast(inst, k, f) for f in inst.families)
    for d, lane in dc_lane.items():
        flow[lane] = sum(flow[market_lane[k]] for k in market_lane if inst.lanes[market_lane[k]].origin == d)
    trucks = {lane: max(1, math.ceil(volume / truck_capacity - EPS)) for lane, volume in flow.items()}
    return Network(market_lane, dc_lane, trucks)


def forecast_over(inst, market, family, first, last):
    """Forecast demand from day first to day last. Days after the horizon use the horizon mean (W6)."""
    mean = mean_forecast(inst, market, family)
    return sum(inst.demand[market, family, t] if t <= inst.horizon else mean for t in range(first, last + 1))


@dataclass
class SimResult:
    production: pd.DataFrame
    shipments: pd.DataFrame
    inventory: pd.DataFrame
    shortages: pd.DataFrame
    overtime: pd.DataFrame
    state: dict  # (plant, family, day) -> 0/1, days 1..horizon+1
    moves: dict  # (plant, from, to, day) -> 0/1
    orders: pd.DataFrame  # every order placed: who, to whom, family, day, cases
    trips: dict  # lane -> trips paid
    loads: pd.DataFrame  # lane, day, cases carried, truck capacity
    network: Network
    notes: list = field(default_factory=list)


def _share(available, wanted):
    """Split available among claims in proportion to what each wants."""
    total = sum(wanted.values())
    if total <= available + EPS:
        return dict(wanted)
    return {k: available * v / total for k, v in wanted.items()} if total > 0 else {k: 0.0 for k in wanted}


def simulate(inst, setup, settings=PolicySettings(), miles=None, network=None, realized=None, capacity_fraction=None):
    """realized: (market, family, day) -> demand that actually occurs; None = the forecast (inst.demand), as in Week 5.
    capacity_fraction: (plant, day) -> share of line hours left (0 during an outage); None = full hours.
    The rules always use the forecast, inst.demand, as the siloed teams would (Task 9)."""
    F, T, H = inst.families, inst.periods, inst.horizon
    actual = realized if realized is not None else inst.demand
    frac = capacity_fraction or {}
    net = network or build_network(inst, miles or {}, settings.truck_capacity)
    lanes = {**net.market_lane, **net.dc_lane}
    served_by = {}  # supplier -> list of (customer, lane)
    for customer, lane in lanes.items():
        served_by.setdefault(inst.lanes[lane].origin, []).append((customer, lane))
    stock_nodes = inst.stock_nodes

    on_hand = {(n, f): inst.initial_inventory.get((n, f), 0.0) for n in stock_nodes for f in F}
    owed = {(c, f): 0.0 for c in lanes for f in F}  # ordered by customer c, not yet shipped by its supplier
    in_transit = []  # (arrival day, dest, family, cases)
    line = dict(setup.initial_setup)
    state, moves = {}, {}
    rows = {"production": [], "shipments": [], "inventory": [], "shortages": [], "overtime": [], "orders": [], "loads": []}
    trips = {lane: 0 for lane in set(lanes.values())}

    def transit_to(node, f):
        return sum(c for (day, dest, g, c) in in_transit if dest == node and g == f)

    def order_up_to(node, customers_of_forecast, lead, order_days, t):
        """Reorder point and target for each family at a site, from the forecast (W2, W3)."""
        result = {}
        for f in F:
            cover = sum(forecast_over(inst, k, f, t + 1, t + lead + settings.review_days) for k in customers_of_forecast)
            daily = sum(mean_forecast(inst, k, f) for k in customers_of_forecast)
            point = cover + inst.ending_stock.get((node, f), 0.0)  # safety stock = the approved targets I4, I5
            result[f] = (point, point + order_days * daily)
        return result

    def place_orders(node, lane, levels, t):
        """If position is at or below the reorder point, order up to the target, within storage (W7)."""
        position = {f: on_hand[node, f] + transit_to(node, f) + owed[node, f] for f in F}
        wanted = {f: levels[f][1] - position[f] if position[f] <= levels[f][0] + EPS else 0.0 for f in F}
        room = inst.storage[node] - sum(position.values())
        wanted = _share(max(room, 0.0), {f: max(v, 0.0) for f, v in wanted.items()})
        for f, cases in wanted.items():
            if cases > EPS:
                owed[node, f] += cases
                rows["orders"].append((node, inst.lanes[lane].origin, f, t, cases))

    def ship(supplier, t):
        """Ship outstanding orders from stock, sharing scarce stock and truck space in proportion."""
        for customer, lane in served_by.get(supplier, []):
            L = inst.lanes[lane].lead_time
            if t + L > H:
                continue  # it would arrive after the horizon (same rule as the LP), and the schedule doesn't run
            trips[lane] += net.trucks[lane]
            capacity = min(net.trucks[lane] * settings.truck_capacity, inst.dock.get(customer, float("inf")) if inst.options.dock else float("inf"))
            send = {f: min(owed[customer, f], on_hand[supplier, f]) for f in F}
            send = _share(capacity, send)
            for f, cases in send.items():
                if cases > EPS:
                    on_hand[supplier, f] -= cases
                    owed[customer, f] -= cases
                    in_transit.append((t + L, customer, f, cases))
                rows["shipments"].append((lane, supplier, customer, f, t, t + L, max(cases, 0.0)))
            rows["loads"].append((lane, t, sum(send.values()), net.trucks[lane] * settings.truck_capacity))

    for t in T:
        # 1. Arrivals.
        for item in [x for x in in_transit if x[0] == t]:
            _, dest, f, cases = item
            on_hand[dest, f] += cases
        in_transit[:] = [x for x in in_transit if x[0] != t]

        # 2. Markets serve demand.
        for k in inst.markets:
            for f in F:
                served = min(on_hand[k, f], actual[k, f, t])
                on_hand[k, f] -= served
                rows["shortages"].append((k, f, t, actual[k, f, t], actual[k, f, t] - served))

        # 3. Markets order from their DC.
        for k, lane in net.market_lane.items():
            levels = order_up_to(k, [k], inst.lanes[lane].lead_time, settings.order_days_market, t)
            place_orders(k, lane, levels, t)

        # 4. DCs ship to markets.
        for d in net.dc_lane:
            ship(d, t)

        # 5. DCs order from their plant. A DC's forecast is the demand of the markets it supplies.
        for d, lane in net.dc_lane.items():
            customers = [k for k, ml in net.market_lane.items() if inst.lanes[ml].origin == d]
            levels = order_up_to(d, customers, inst.lanes[lane].lead_time, settings.order_days_dc, t)
            position = {f: on_hand[d, f] + transit_to(d, f) + owed[d, f] - sum(owed[k, f] for k in customers) for f in F}
            wanted = {f: levels[f][1] - position[f] if position[f] <= levels[f][0] + EPS else 0.0 for f in F}
            room = inst.storage[d] - sum(on_hand[d, f] + transit_to(d, f) + owed[d, f] for f in F)
            wanted = _share(max(room, 0.0), {f: max(v, 0.0) for f, v in wanted.items()})
            for f, cases in wanted.items():
                if cases > EPS:
                    owed[d, f] += cases
                    rows["orders"].append((d, inst.lanes[lane].origin, f, t, cases))

        # 6. Plants make to order. Rows are written after shipping, once the storage trim is known.
        today = {}
        for p in inst.plants:
            customers = [d for d, lane in net.dc_lane.items() if inst.lanes[lane].origin == p]
            need = {f: max(sum(owed[d, f] for d in customers) - on_hand[p, f], 0.0) for f in F}
            start = line[p]
            other = next(f for f in F if f != start)
            for f in F:
                state[p, f, t] = 1 if f == start else 0
            share = frac.get((p, t), 1.0)  # an outage leaves this share of the plant's hours (0 = shut)
            switch = need[other] > EPS and share > 0
            lost = setup.changeover_hours[p, start, other] if switch else 0.0
            available = share * (inst.line_hours[p] + (inst.overtime_cap[p] if (inst.options.overtime and settings.use_overtime) else 0.0)) - lost
            hours = {f: need[f] * inst.hours_per_case[p, f] for f in F}
            hours = _share(max(available, 0.0), hours)
            made = {f: hours[f] / inst.hours_per_case[p, f] for f in F}
            for f in F:
                on_hand[p, f] += made[f]
            moves[p, start, other, t] = 1 if switch else 0
            moves[p, other, start, t] = 0
            if switch:
                line[p] = other  # make the current product first, then switch and finish the day on the other
            today[p] = (made, lost)

        # 7. Plants ship to DCs.
        for p in inst.plants:
            ship(p, t)

        # 7b. A factory doesn't make what it can neither ship nor store (W5). Any of today's output
        # still at the plant above its storage limit is not made. What shipped is unaffected,
        # because only stock left behind is removed, in proportion to each product's leftover.
        for p in inst.plants:
            made, lost = today[p]
            over = sum(on_hand[p, f] for f in F) - inst.storage[p]
            if over > EPS:
                left = {f: min(on_hand[p, f], made[f]) for f in F}
                total = sum(left.values())
                cut = {f: over * left[f] / total if total > 0 else 0.0 for f in F}
                for f in F:
                    made[f] -= cut[f]
                    on_hand[p, f] -= cut[f]
            hours = {f: made[f] * inst.hours_per_case[p, f] for f in F}
            for f in F:
                rows["production"].append((p, f, t, made[f], hours[f]))
            rows["overtime"].append((p, t, max(sum(hours.values()) + lost - inst.line_hours[p], 0.0)))

        # 8. End-of-day stock.
        for n in stock_nodes:
            for f in F:
                rows["inventory"].append((n, f, t, on_hand[n, f]))

    for p in inst.plants:
        for f in F:
            state[p, f, H + 1] = 1 if f == line[p] else 0

    frame = lambda key, cols: pd.DataFrame(rows[key], columns=cols)
    return SimResult(
        production=frame("production", ["node_id", "product_id", "day", "cases", "line_hours"]),
        shipments=frame("shipments", ["lane_id", "origin", "dest", "product_id", "ship_day", "arrival_day", "cases"]),
        inventory=frame("inventory", ["node_id", "product_id", "day", "cases"]),
        shortages=frame("shortages", ["node_id", "product_id", "day", "demand", "shortage"]),
        overtime=frame("overtime", ["node_id", "day", "hours"]) if inst.options.overtime else pd.DataFrame(columns=["node_id", "day", "hours"]),
        state=state, moves=moves,
        orders=frame("orders", ["customer", "supplier", "product_id", "day", "cases"]),
        trips=trips,
        loads=frame("loads", ["lane_id", "day", "cases", "capacity"]),
        network=net,
    )
