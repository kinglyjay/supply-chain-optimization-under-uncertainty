"""Operational parameters: network, production, labor, fleet, inventory and service.

All sizes use mean demand from the last 364 training days, so no holdout demand
influences any parameter.
"""
import math

import numpy as np
import pandas as pd


def great_circle_miles(lat1, lon1, lat2, lon2):
    earth_radius_miles = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * earth_radius_miles * math.asin(math.sqrt(h))


def mean_train_demand(history, window_days):
    recent = history[(history["day"] <= 0) & (history["day"] > -window_days) & (history["is_closure"] == 0)]
    return recent.groupby(["node_id", "product_id"])["demand_cases"].mean()


def build_lanes(config):
    cfg = config["lanes"]
    nodes = {n["node_id"]: n for n in config["nodes"]}
    plants = [n for n, v in nodes.items() if v["node_type"] == "plant"]
    dcs = [n for n, v in nodes.items() if v["node_type"] == "dc"]
    markets = [n for n, v in nodes.items() if v["node_type"] == "market"]
    pairs = [(p, d, "plant_dc") for p in plants for d in dcs] + [(d, m, "dc_market") for d in dcs for m in markets]
    rows = []
    for origin, dest, kind in pairs:
        a, b = nodes[origin], nodes[dest]
        miles = great_circle_miles(a["latitude"], a["longitude"], b["latitude"], b["longitude"])
        road = miles * cfg["road_circuity_factor"]
        if road > cfg["two_day_max_road_miles"]:
            raise ValueError(f"Lane {origin}-{dest} needs more than 2 days ({road:.0f} road miles)")
        lead = 1 if road <= cfg["one_day_max_road_miles"] else 2
        trip = cfg["trip_fixed_cost"] + cfg["trip_cost_per_mile"] * road
        rows.append((f"{origin}-{dest}", origin, dest, kind, round(miles, 2), round(road, 2), lead, cfg["cost_per_case_handling"], round(trip, 2)))
    columns = ["lane_id", "origin_node_id", "dest_node_id", "lane_type", "great_circle_miles", "road_miles", "lead_time_days", "cost_per_case", "cost_per_trip"]
    return pd.DataFrame(rows, columns=columns)


def nearest_dc(lanes):
    """Sizing rule only: a market counts toward its nearest DC. The model may route differently."""
    outbound = lanes[lanes["lane_type"] == "dc_market"]
    pick = outbound.loc[outbound.groupby("dest_node_id")["road_miles"].idxmin()]
    return dict(zip(pick["dest_node_id"], pick["origin_node_id"]))


def draw_unit_costs(config, plants, products):
    """Unit costs inside the published range, with plants close for each family.

    Each family gets a low cost, and each other plant a cost up to the allowed gap
    above it. The lower-cost plant is random, so neither plant is favoured by design.
    """
    gap = config["production"]["max_plant_unit_cost_gap"]
    low, high = config["gruson_recipe"]["production_cost_range"]
    rng = np.random.default_rng([config["seed"], 3])
    costs = {}
    for f in products:
        base = rng.uniform(low, high / (1 + gap))
        order = rng.permutation(len(plants))
        for position, plant_index in enumerate(order):
            value = base if position == 0 else base * (1 + rng.uniform(0, gap))
            # Round down so rounding can't push the ratio past the gap.
            costs[(plants[plant_index], f)] = float(np.floor(value * 1e4) / 1e4) if position else float(np.ceil(value * 1e4) / 1e4)
    return costs


def family_prices(market_params, mean_demand):
    """One real M5 case price per family: market prices weighted by mean training demand."""
    weights = mean_demand.rename("weight").reset_index()
    merged = market_params.merge(weights, on=["node_id", "product_id"])
    return merged.groupby("product_id").apply(
        lambda g: float(np.average(g["avg_price_per_case"], weights=g["weight"])), include_groups=False
    )


def build_cost_share_preset(config, production, price):
    """Sensitivity preset (P4): unit cost = a share of the family's real M5 price. Owner's choice: 70%.

    The two plants keep their relative cost gap for each family, so P1 stays the cheaper plant by the
    same proportion. Nothing else changes: setup costs keep their base values (theta becomes the implied
    ratio), and changeover, holding and transport costs are the base ones.
    """
    share = config["sensitivity_presets"]["cost_share_70"]["unit_cost_share_of_price"]
    new = production.copy()
    mean = new.groupby("product_id")["unit_production_cost"].transform("mean")
    new["unit_production_cost"] = (share * new["product_id"].map(price) * new["unit_production_cost"] / mean).round(4)
    new["setup_theta"] = (new["setup_cost"] / new["unit_production_cost"]).round(6)
    return new


def build_realistic_cost_preset(config, production, inventory, market_params, mean_demand):
    """Sensitivity preset: holding and setup costs proportional to real M5 case prices."""
    preset = config["sensitivity_presets"]["realistic_costs"]
    price = family_prices(market_params, mean_demand)
    daily_rate = preset["annual_carrying_rate"] / preset["days_per_year"]
    new_inventory = inventory.copy()
    new_inventory["holding_cost_per_case_day"] = (new_inventory["product_id"].map(price) * daily_rate).round(6)
    new_production = production.copy()
    new_production["setup_cost"] = (new_production["product_id"].map(price) * preset["setup_cost_in_case_prices"]).round(2)
    new_production["setup_theta"] = (new_production["setup_cost"] / new_production["unit_production_cost"]).round(6)
    return new_production, build_changeover(config, price), new_inventory, price


def build_production(config, mean_demand):
    prod, recipe = config["production"], config["gruson_recipe"]
    products = [p["product_id"] for p in config["products"]]
    plants = [n["node_id"] for n in config["nodes"] if n["node_type"] == "plant"]
    family_totals = mean_demand.groupby("product_id").sum()
    crew = config["labor"]["crew_size"]

    # Mean demand-hours per day at each plant with an hours-per-case scale of 1.
    unit_hours = {
        p: sum(prod["plant_demand_share"][p] * family_totals[f] * prod["plant_speed_factor"][p] * prod["family_speed_factor"][f] for f in products)
        for p in plants
    }
    # Choose the scale so the plants average the configured hours at the base factor.
    scale = prod["average_line_hours_at_base_c"] / (recipe["capacity_factor_base"] * np.mean(list(unit_hours.values())))

    unit_cost = draw_unit_costs(config, plants, products)

    rows = []
    for c_factor in recipe["capacity_factors"]:
        for p in plants:
            line_hours = c_factor * unit_hours[p] * scale
            for f in products:
                hours = scale * prod["plant_speed_factor"][p] * prod["family_speed_factor"][f]
                cost = unit_cost[(p, f)]
                rows.append(
                    (p, f, c_factor, round(hours, 8), round(1 / hours, 4), round(hours * crew, 6), cost,
                     recipe["theta_base"], round(recipe["theta_base"] * cost, 2), round(line_hours, 4),
                     int(prod["initial_setup"][p] == f))
                )
    columns = ["node_id", "product_id", "tightness_c", "hours_per_case", "cases_per_hour", "labor_hours_per_case",
               "unit_production_cost", "setup_theta", "setup_cost", "line_hours_per_day", "initial_setup"]
    return pd.DataFrame(rows, columns=columns)


def build_changeover(config, price):
    """Changeover cost = k case prices of the family switched to, scaled by that direction's hours (R9).

    k is the owner's choice (10, decided 2026-11-07). The k-price amount is rounded to cents first,
    the same rounding the realistic preset uses for its setup cost, so the two give identical costs.
    """
    cfg = config["changeover"]
    products = [p["product_id"] for p in config["products"]]
    plants = [n["node_id"] for n in config["nodes"] if n["node_type"] == "plant"]
    setup = {g: round(float(price[g]) * cfg["cost_in_case_prices"], 2) for g in products}
    mean_hours = np.mean(list(cfg["hours"].values()))
    rows = []
    for p in plants:
        for f in products:
            for g in products:
                if f == g:
                    continue
                listed = cfg["hours"][f"{f}->{g}"]
                hours = listed * cfg["plant_time_factor"][p]
                # Harder changeovers cost proportionally more. Both plants use the base hours, so costs match.
                cost = setup[g] * listed / mean_hours
                rows.append((p, f, g, round(hours, 4), round(cost, 2)))
    return pd.DataFrame(rows, columns=["node_id", "from_product_id", "to_product_id", "changeover_hours", "changeover_cost"])


def build_labor(config):
    cfg = config["labor"]
    plants = [n["node_id"] for n in config["nodes"] if n["node_type"] == "plant"]
    rows = []
    for p in plants:
        for k in range(1, cfg["shifts_per_plant"] + 1):
            rows.append((p, k, cfg["shift_hours"], cfg["crew_size"], cfg["max_workers"][str(k)], cfg["regular_rate"],
                         cfg["regular_rate"] * cfg["overtime_multiplier"], cfg["overtime_cap_hours_per_day"], cfg["available_mask"]))
    return pd.DataFrame(rows, columns=["node_id", "shift_id", "shift_hours", "crew_size", "max_workers", "regular_rate",
                                       "overtime_rate", "overtime_cap_hours_per_day", "available_mask"])


def build_fleet(config, lanes, mean_demand):
    """N-bar: margin times mean truck-days needed under the sizing-only routing rule."""
    cfg, prod = config["fleet"], config["production"]
    assign = nearest_dc(lanes)
    market_totals = mean_demand.groupby("node_id").sum()
    lead = lanes.set_index(["origin_node_id", "dest_node_id"])["lead_time_days"]
    need = 0.0
    dc_flow = {}
    for market, dc in assign.items():
        need += market_totals[market] / cfg["truck_capacity_cases"] * 2 * lead[(dc, market)]
        dc_flow[dc] = dc_flow.get(dc, 0.0) + market_totals[market]
    for dc, flow in dc_flow.items():
        for plant, share in prod["plant_demand_share"].items():
            need += share * flow / cfg["truck_capacity_cases"] * 2 * lead[(plant, dc)]
    size = int(math.ceil(need * cfg["fleet_margin"]))
    frame = pd.DataFrame(
        [("FLEET1", cfg["truck_capacity_cases"], size, cfg["max_extra_trucks_per_day"], cfg["premium_cost_per_truck_day"])],
        columns=["fleet_id", "truck_capacity_cases", "fleet_size_trucks", "max_extra_trucks_per_day", "premium_cost_per_truck_day"],
    )
    return frame, need


def build_inventory(config, lanes, history, mean_demand, forecasts):
    """Opening stock and ending-stock targets. Markets open with their day 1 forecast."""
    inv, recipe, prod = config["inventory"], config["gruson_recipe"], config["production"]
    day_one = forecasts[forecasts["day"] == 1].set_index(["node_id", "product_id"])["forecast_cases"]
    products = [p["product_id"] for p in config["products"]]
    assign = nearest_dc(lanes)
    recent = history[(history["day"] <= 0) & (history["day"] > -364) & (history["is_closure"] == 0)]
    variance = recent.groupby(["node_id", "product_id"])["demand_cases"].var()
    rng = np.random.default_rng([config["seed"], 4])
    low, high = recipe["holding_cost_range"]
    rows = []
    for node in config["nodes"]:
        nid, kind = node["node_id"], node["node_type"]
        for f in products:
            holding = round(float(rng.uniform(low, high)), 4)
            if kind == "market":
                # Four decimals, so opening stock equals the rounded day 1 demand in demand_scenarios.
                rows.append((nid, f, holding, round(float(day_one[(nid, f)]), 4), round(inv["market_ending_stock_days"] * mean_demand[(nid, f)], 2)))
                continue
            if kind == "dc":
                served = [m for m, d in assign.items() if d == nid]
                flow = sum(mean_demand[(m, f)] for m in served)
                sigma = math.sqrt(sum(variance[(m, f)] for m in served))
                safety = inv["safety_stock_z"] * sigma * math.sqrt(inv["safety_stock_lead_days"])
                initial = max(inv["dc_initial_days"] * flow, safety)
            else:
                total = mean_demand.xs(f, level="product_id").sum()
                initial, safety = inv["plant_initial_days"] * prod["plant_demand_share"][nid] * total, 0.0
            rows.append((nid, f, holding, round(initial, 2), round(safety, 2)))
    return pd.DataFrame(rows, columns=["node_id", "product_id", "holding_cost_per_case_day", "initial_inventory_cases", "safety_stock_cases"])


def dock_limit(config, kind, flow):
    """Cases a site can receive per day: 2 x mean daily flow (N6), but never less than one full truck.

    The truck floor is the owner's decision of 2026-11-07. Without it, Houston (563) couldn't unload
    a single full truck in a day.
    """
    sizing = config["capacity_sizing"]
    floor = sizing.get("dock_minimum_truckloads", 0) * config["fleet"]["truck_capacity_cases"]
    return max(round(sizing["dock_multiple_of_mean_flow"][kind] * flow, 0), float(floor))


def build_nodes(config, lanes, mean_demand):
    sizing, prod = config["capacity_sizing"], config["production"]
    assign = nearest_dc(lanes)
    market_totals = mean_demand.groupby("node_id").sum()
    total = market_totals.sum()
    rows = []
    for node in config["nodes"]:
        nid, kind = node["node_id"], node["node_type"]
        if kind == "market":
            flow = market_totals[nid]
        elif kind == "dc":
            flow = sum(market_totals[m] for m, d in assign.items() if d == nid)
        else:
            flow = prod["plant_demand_share"][nid] * total
        rows.append(
            (nid, kind, node["name"], node["city"], node["state"], node["latitude"], node["longitude"],
             round(sizing["storage_days"][kind] * flow, 0), dock_limit(config, kind, flow),
             "+".join(node["m5_stores"]) if node["m5_stores"] else "-")
        )
    return pd.DataFrame(rows, columns=["node_id", "node_type", "name", "city", "state", "latitude", "longitude",
                                       "storage_capacity_cases", "dock_capacity_cases_per_day", "m5_stores"])


def build_market_params(config, prices):
    service = config["service"]
    units = config["m5_units_per_case"]
    frame = prices.copy()
    frame["avg_price_per_case"] = (frame["price_per_unit"] * units).round(4)
    frame["fill_rate_target"] = service["fill_rate_target"]
    frame["shortage_penalty_per_case"] = (frame["avg_price_per_case"] * service["shortage_penalty_price_multiple"]).round(4)
    return frame[["node_id", "product_id", "avg_price_per_case", "fill_rate_target", "shortage_penalty_per_case"]]
