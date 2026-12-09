"""Dataset validation. Every check returns a named result; none repairs data."""
import math
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .schema import BY_NAME, TABLES

TOL = 1e-9


@dataclass
class Result:
    group: str
    name: str
    passed: bool
    detail: str = ""


BASE, REALISTIC, EMPIRICAL, COST_SHARE = "base", "realistic_costs", "empirical_error_growth", "cost_share_70"


def load_tables(final_dir):
    tables = {}
    for table in TABLES:
        path = Path(final_dir) / table.filename
        if path.exists():
            dtypes = {c.name: str for c in table.columns if c.dtype == "str"}
            tables[table.name] = pd.read_csv(path, dtype=dtypes)
    return tables


def load_preset(final_dir, sensitivity_dir, preset):
    """Base tables with the preset's files laid over them."""
    tables = load_tables(final_dir)
    tables.update(load_tables(Path(sensitivity_dir) / preset))
    return tables


def check_approved_values(c, t, config):
    approved = config["approved_values"]
    c.check("Approved values", "12 M5 units per case", (t["products"]["m5_units_per_case"] == approved["m5_units_per_case"]).all())
    c.check("Approved values", "fleet of 18 trucks", t["fleet"]["fleet_size_trucks"].iloc[0] == approved["fleet_size_trucks"], t["fleet"]["fleet_size_trucks"].iloc[0])
    total = t["disruptions"]["probability"].sum()
    c.check("Approved values", "total outage probability is 20%", abs(total - approved["total_outage_probability"]) < TOL, f"{total:.4f}")
    combos = set(zip(t["disruptions"]["node_id"], t["disruptions"]["duration_days"]))
    c.check("Approved values", "all 6 plant-duration combinations appear once", len(combos) == 6 and len(t["disruptions"]) == 6, sorted(combos))
    stores = {n["node_id"]: "+".join(n["m5_stores"]) for n in config["nodes"] if n["m5_stores"]}
    nodes = t["nodes"].set_index("node_id")["m5_stores"]
    c.check("Approved values", "store-to-market mapping matches config", all(nodes[k] == v for k, v in stores.items()))


def check_plant_cost_gap(c, t, config):
    gap = config["production"]["max_plant_unit_cost_gap"]
    costs = t["production_params"].drop_duplicates(["node_id", "product_id"]).groupby("product_id")["unit_production_cost"]
    ratio = costs.max() / costs.min()
    c.check("Parameter rules", "plant unit costs per family are within the allowed gap", (ratio <= 1 + gap + 1e-9).all(), ratio.round(4).to_dict())


class Checker:
    def __init__(self):
        self.results = []

    def check(self, group, name, passed, detail=""):
        self.results.append(Result(group, name, bool(passed), str(detail)))


def _keyset(frame, columns):
    return set(map(tuple, frame[list(columns)].drop_duplicates().to_numpy().tolist()))


def check_structure(c, t):
    for table in TABLES:
        present = table.name in t
        c.check("Files and columns", f"{table.filename} exists", present)
        if not present:
            continue
        c.check("Files and columns", f"{table.name} columns match the schema", list(t[table.name].columns) == table.column_names, list(t[table.name].columns))


def check_types_and_missing(c, t):
    for table in TABLES:
        frame = t.get(table.name)
        if frame is None:
            continue
        for col in table.columns:
            if col.name not in frame:
                continue
            series = frame[col.name]
            if not col.nullable:
                count = int(series.isna().sum())
                c.check("Missing values", f"{table.name}.{col.name} has no missing values", count == 0, f"{count} missing")
            present = series.dropna()
            if col.dtype == "int":
                ok = pd.api.types.is_numeric_dtype(present) and bool((present == present.round()).all())
            elif col.dtype == "float":
                ok = pd.api.types.is_numeric_dtype(present) and bool(np.isfinite(present.astype(float)).all())
            elif col.dtype == "date":
                ok = pd.to_datetime(present, format="%Y-%m-%d", errors="coerce").notna().all()
            else:
                ok = True
            c.check("Data types", f"{table.name}.{col.name} is {col.dtype}", ok)


def check_keys(c, t):
    for table in TABLES:
        frame = t.get(table.name)
        if frame is None:
            continue
        dupes = int(frame.duplicated(list(table.primary_key)).sum())
        c.check("Duplicate keys", f"{table.name} primary key is unique", dupes == 0, f"{dupes} duplicates on {table.primary_key}")
        for child, parent, parent_col in table.foreign_keys:
            if parent not in t:
                continue
            orphans = set(frame[child].dropna()) - set(t[parent][parent_col])
            c.check("Foreign keys", f"{table.name}.{child} -> {parent}.{parent_col}", not orphans, f"orphans: {sorted(map(str, orphans))[:5]}")


def check_node_relationships(c, t):
    nodes = t["nodes"].set_index("node_id")["node_type"]
    plants, dcs, markets = [set(nodes[nodes == k].index) for k in ("plant", "dc", "market")]
    c.check("Node relationships", "2 plants, 2 DCs and 5 markets", (len(plants), len(dcs), len(markets)) == (2, 2, 5), (len(plants), len(dcs), len(markets)))
    c.check("Node relationships", "2 product families", len(t["products"]) == 2, len(t["products"]))
    for table, label, allowed in (
        ("demand_history", "demand only at markets", markets),
        ("demand_scenarios", "scenario demand only at markets", markets),
        ("market_params", "market_params only at markets", markets),
        ("production_params", "production only at plants", plants),
        ("changeover", "changeovers only at plants", plants),
        ("labor", "labor only at plants", plants),
        ("disruptions", "outages only at plants", plants),
    ):
        wrong = set(t[table]["node_id"]) - allowed
        c.check("Node relationships", label, not wrong, sorted(wrong))
    lanes = t["lanes"]
    origin, dest = lanes["origin_node_id"].map(nodes), lanes["dest_node_id"].map(nodes)
    plant_dc = (origin == "plant") & (dest == "dc") & (lanes["lane_type"] == "plant_dc")
    dc_market = (origin == "dc") & (dest == "market") & (lanes["lane_type"] == "dc_market")
    c.check("Node relationships", "lanes run plant to DC or DC to market", (plant_dc | dc_market).all(), lanes.loc[~(plant_dc | dc_market), "lane_id"].tolist())
    c.check("Node relationships", "no lane returns to its origin", (lanes["origin_node_id"] != lanes["dest_node_id"]).all())
    expected = {(p, d) for p in plants for d in dcs} | {(d, m) for d in dcs for m in markets}
    c.check("Node relationships", "all plant-DC and DC-market lanes exist", _keyset(lanes, ["origin_node_id", "dest_node_id"]) == expected, f"{len(lanes)} lanes")
    c.check("Node relationships", "lane_id matches origin and destination", (lanes["lane_id"] == lanes["origin_node_id"] + "-" + lanes["dest_node_id"]).all())


def check_lead_times(c, t, config=None):
    lanes = t["lanes"]
    c.check("Lead times", "all lead times are 1 or 2 days", lanes["lead_time_days"].isin([1, 2]).all(), sorted(lanes["lead_time_days"].unique().tolist()))
    c.check("Lead times", "both 1-day and 2-day lanes exist", set(lanes["lead_time_days"]) == {1, 2}, lanes["lead_time_days"].value_counts().to_dict())
    if config:
        limit = config["lanes"]["one_day_max_road_miles"]
        expected = np.where(lanes["road_miles"] <= limit, 1, 2)
        c.check("Lead times", "lead times follow the distance rule", (lanes["lead_time_days"] == expected).all())
    nodes = t["nodes"].set_index("node_id")
    worst = 0.0
    for row in lanes.itertuples():
        a, b = nodes.loc[row.origin_node_id], nodes.loc[row.dest_node_id]
        p1, p2, dl = map(math.radians, (a.latitude, b.latitude, b.longitude - a.longitude))
        h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
        worst = max(worst, abs(2 * 3958.8 * math.asin(math.sqrt(h)) - row.great_circle_miles))
    c.check("Lead times", "distances match the coordinates", worst < 0.02, f"largest gap {worst:.4f} miles")


def check_nonnegative(c, t):
    for table in TABLES:
        frame = t.get(table.name)
        if frame is None:
            continue
        for col in table.columns:
            if col.nonneg and col.name in frame and pd.api.types.is_numeric_dtype(frame[col.name]):
                count = int((frame[col.name] < 0).sum())
                c.check("Negative values", f"{table.name}.{col.name} is not negative", count == 0, f"{count} negative")
    required_positive = {
        "production_params": ["hours_per_case", "cases_per_hour", "unit_production_cost", "setup_cost", "line_hours_per_day"],
        "changeover": ["changeover_hours", "changeover_cost"],
        "labor": ["shift_hours", "crew_size", "max_workers", "regular_rate", "overtime_rate"],
        "fleet": ["truck_capacity_cases", "fleet_size_trucks"],
        "lanes": ["road_miles", "cost_per_trip"],
        "inventory_params": ["holding_cost_per_case_day"],
        "market_params": ["shortage_penalty_per_case"],
    }
    for name, columns in required_positive.items():
        for col in columns:
            c.check("Negative values", f"{name}.{col} is strictly positive", (t[name][col] > 0).all())


def check_probabilities(c, t):
    scen = t["demand_scenarios"]
    per = scen.groupby("scenario_id")["probability"]
    c.check("Scenario probabilities", "one probability per scenario", (per.nunique() == 1).all())
    probs = per.first()
    c.check("Scenario probabilities", "probabilities sum to 1", abs(probs.sum() - 1.0) < TOL, f"sum = {probs.sum():.12f}")
    c.check("Scenario probabilities", "all probabilities are in (0, 1]", ((probs > 0) & (probs <= 1)).all())
    out = t["disruptions"]
    matched = out["scenario_id"].map(probs)
    c.check("Scenario probabilities", "disruption probability equals its scenario's", (abs(out["probability"] - matched) < TOL).all())
    total = out["probability"].sum()
    c.check("Scenario probabilities", "total disruption probability is at most 1", total <= 1 + TOL, f"{total:.4f}")


def check_horizon(c, t):
    cal = t["calendar"]
    horizon = cal[cal["period"] == "horizon"].sort_values("day")
    c.check("21-day horizon", "exactly 21 horizon days numbered 1-21", horizon["day"].tolist() == list(range(1, 22)), len(horizon))
    dates = pd.to_datetime(cal.sort_values("day")["date"])
    c.check("21-day horizon", "calendar dates are consecutive", (dates.diff().dropna() == pd.Timedelta(days=1)).all())
    c.check("21-day horizon", "history is exactly day <= 0", (cal.loc[cal["period"] == "history", "day"] <= 0).all())
    scen_days = sorted(t["demand_scenarios"]["day"].unique().tolist())
    c.check("21-day horizon", "scenarios cover days 1-21", scen_days == list(range(1, 22)), scen_days[:3])
    out = t["disruptions"]
    c.check("21-day horizon", "outages lie inside the horizon", ((out["start_day"] >= 1) & (out["end_day"] <= 21)).all())


def check_disruptions(c, t):
    out = t["disruptions"]
    c.check("Disruptions", "outages last 2 to 4 days", out["duration_days"].between(2, 4).all(), sorted(out["duration_days"].unique().tolist()))
    c.check("Disruptions", "end_day = start_day + duration - 1", (out["end_day"] == out["start_day"] + out["duration_days"] - 1).all())
    c.check("Disruptions", "at most one outage per scenario", not out["scenario_id"].duplicated().any())
    c.check("Disruptions", "capacity fraction is in [0, 1]", out["capacity_fraction"].between(0, 1).all())


def check_demand(c, t, config=None, profile=BASE):
    hist, scen, cal, prod = t["demand_history"], t["demand_scenarios"], t["calendar"], t["products"]
    k = int(prod["m5_units_per_case"].iloc[0])
    c.check("Demand consistency", "one scaling constant for all families", prod["m5_units_per_case"].nunique() == 1)
    gap = (hist["demand_cases"] - hist["m5_units"] / k).abs().max()
    c.check("Demand consistency", "demand_cases = m5_units / constant", gap < 1e-5, f"largest gap {gap:.2e}")
    panel = hist.groupby(["node_id", "product_id"])["day"].nunique()
    c.check("Demand consistency", "history panel is complete", (panel == len(cal)).all() and len(panel) == 10, panel.unique().tolist())
    expected_split = np.where(hist["day"] > 0, "holdout", "train")
    c.check("Demand consistency", "split matches day (holdout = 1-21)", (hist["split"] == expected_split).all())
    c.check("Demand consistency", "no closure flags in the holdout", (hist.loc[hist["split"] == "holdout", "is_closure"] == 0).all())

    sizes = scen.groupby("scenario_id").size()
    c.check("Demand consistency", "scenario panel is complete (210 rows each)", (sizes == 210).all(), sizes.unique().tolist())
    spread = scen.groupby(["node_id", "product_id", "day"])["forecast_cases"].nunique().max()
    c.check("Demand consistency", "forecast is equal across scenarios", spread == 1, f"max distinct {spread}")

    first = scen[scen["scenario_id"] == scen["scenario_id"].min()]
    ordered = first.sort_values(["node_id", "product_id", "day"])
    if profile != EMPIRICAL:  # the empirical case keeps the backtest's own profile, which need not grow
        strict = ordered.groupby(["node_id", "product_id"])["error_sigma_log"].apply(lambda s: bool((s.diff().dropna() > 0).all()))
        c.check("Demand consistency", "forecast error sigma strictly grows with horizon", strict.all())
        if config:
            minimum = config["forecast"]["assumed_min_sigma_ratio_h21_to_h1"]
            ends = ordered.groupby(["node_id", "product_id"])["error_sigma_log"].agg(["first", "last"])
            ratio = (ends["last"] / ends["first"]).min()
            c.check("Demand consistency", "sigma(21) / sigma(1) meets the configured minimum", ratio >= minimum - 1e-3, f"lowest ratio {ratio:.3f}")

        frame = scen.assign(ratio=np.log(scen["demand_cases"] / scen["forecast_cases"]))
        realised = frame.groupby(["product_id", "day"])["ratio"].std()
        early = realised[realised.index.get_level_values("day") <= 7].mean()
        late = realised[realised.index.get_level_values("day") >= 15].mean()
        c.check("Demand consistency", "scenario spread is larger late than early", late > early, f"days 1-7 {early:.4f}, days 15-21 {late:.4f}")

    totals = scen.groupby(["scenario_id", "node_id", "product_id"])[["demand_cases", "forecast_cases"]].sum()
    grouped = totals.groupby(["node_id", "product_id"])
    n = scen["scenario_id"].nunique()
    z = ((grouped["demand_cases"].mean() - grouped["forecast_cases"].mean()) / (grouped["demand_cases"].std() / math.sqrt(n))).abs()
    c.check("Demand consistency", "scenario means are consistent with forecasts (|z| < 4)", (z < 4).all(), f"largest |z| {z.max():.2f}")

    train = hist[hist["split"] == "train"]
    recent = train[train["day"] > -28].groupby(["node_id", "product_id"])["demand_cases"].mean()
    forecast_mean = scen[scen["scenario_id"] == scen["scenario_id"].min()].groupby(["node_id", "product_id"])["forecast_cases"].mean()
    ratio = (forecast_mean / recent)
    c.check("Demand consistency", "forecast mean is within 15% of the last 28 days", ratio.between(0.85, 1.15).all(), f"range {ratio.min():.3f}-{ratio.max():.3f}")


def check_raw_agreement(c, t, config, zip_path):
    """Recompute store-level totals from the archive by a separate code path."""
    with zipfile.ZipFile(zip_path) as archive:
        with archive.open("sales_train_evaluation.csv") as handle:
            sales = pd.read_csv(handle)
    day_columns = [col for col in sales.columns if col.startswith("d_")]
    sales["total"] = sales[day_columns].to_numpy().sum(axis=1)
    by_store_cat = sales.groupby(["store_id", "cat_id"])["total"].sum()
    hist = t["demand_history"]
    for node in config["nodes"]:
        for product in config["products"]:
            if not node["m5_stores"]:
                continue
            raw = sum(by_store_cat[(s, product["m5_category"])] for s in node["m5_stores"])
            stored = hist[(hist["node_id"] == node["node_id"]) & (hist["product_id"] == product["product_id"])]["m5_units"].sum()
            c.check("Demand consistency", f"{node['node_id']} {product['product_id']} total matches raw M5", raw == stored, f"raw {raw}, stored {stored}")
    used = {s for n in config["nodes"] for s in n["m5_stores"]}
    c.check("Demand consistency", "every M5 store maps to exactly one market", used == set(sales["store_id"]) and sum(len(n["m5_stores"]) for n in config["nodes"]) == len(used))


def check_fleet_covers_mean_need(c, t):
    """Mean truck-days if each market uses its nearest DC and plants split supply evenly."""
    lanes, fleet = t["lanes"], t["fleet"]
    hist = t["demand_history"]
    recent = hist[(hist["day"] <= 0) & (hist["day"] > -364) & (hist["is_closure"] == 0)]
    mean_flow = recent.groupby(["node_id", "product_id"])["demand_cases"].mean().groupby("node_id").sum()
    capacity = fleet["truck_capacity_cases"].iloc[0]
    outbound = lanes[lanes["lane_type"] == "dc_market"]
    pick = outbound.loc[outbound.groupby("dest_node_id")["road_miles"].idxmin()]
    need = (pick["dest_node_id"].map(mean_flow) / capacity * 2 * pick["lead_time_days"]).sum()
    dc_flow = pick.assign(flow=pick["dest_node_id"].map(mean_flow)).groupby("origin_node_id")["flow"].sum()
    inbound = lanes[lanes["lane_type"] == "plant_dc"]
    plants = inbound["origin_node_id"].nunique()
    need += (inbound["dest_node_id"].map(dc_flow) / plants / capacity * 2 * inbound["lead_time_days"]).sum()
    size = fleet["fleet_size_trucks"].iloc[0]
    c.check("Capacity sizing", "fleet covers mean truck-day need", size >= need, f"fleet {size}, mean need {need:.1f}")


def check_recipe_and_sizing(c, t, config=None, profile=BASE):
    prod, inv, nodes, lanes, market = t["production_params"], t["inventory_params"], t["nodes"], t["lanes"], t["market_params"]
    labor, fleet, change = t["labor"], t["fleet"], t["changeover"]
    if config:
        recipe = config["gruson_recipe"]
        low, high = recipe["production_cost_range"]
        if profile == COST_SHARE:
            share = config["sensitivity_presets"][COST_SHARE]["unit_cost_share_of_price"]
            prices = t["market_params"].groupby("product_id")["avg_price_per_case"].agg(["min", "max"])
            mean_cost = prod.groupby("product_id")["unit_production_cost"].mean()
            ok = ((mean_cost >= prices["min"] * share - 1e-3) & (mean_cost <= prices["max"] * share + 1e-3)).all()
            c.check("Parameter rules", "preset unit cost averages 70% of case price for each family", ok, "; ".join(f"{f}: {mean_cost[f]:.4f}" for f in mean_cost.index))
        else:
            c.check("Parameter rules", "unit production cost is inside the published range", prod["unit_production_cost"].between(low, high).all())
        c.check("Parameter rules", "capacity factors are the published values", sorted(prod["tightness_c"].unique().tolist()) == recipe["capacity_factors"])
        check_plant_cost_gap(c, t, config)
        if profile == REALISTIC:
            preset = config["sensitivity_presets"][REALISTIC]
            prices = t["market_params"].groupby("product_id")["avg_price_per_case"].agg(["min", "max"])
            rate = preset["annual_carrying_rate"] / preset["days_per_year"]
            holding = inv.groupby("product_id")["holding_cost_per_case_day"].agg(["min", "max"])
            ok = ((holding["min"] >= prices["min"] * rate - 1e-6) & (holding["max"] <= prices["max"] * rate + 1e-6)).all()
            c.check("Parameter rules", "preset holding cost is proportional to case price", ok)
            setup = prod.groupby("product_id")["setup_cost"].agg(["min", "max"])
            multiple = preset["setup_cost_in_case_prices"]
            ok = ((setup["min"] >= prices["min"] * multiple - 0.01) & (setup["max"] <= prices["max"] * multiple + 0.01)).all()
            c.check("Parameter rules", "preset setup cost is proportional to case price", ok)
        else:
            low, high = recipe["holding_cost_range"]
            c.check("Parameter rules", "holding cost is inside the published range", inv["holding_cost_per_case_day"].between(low, high).all())
            if profile != COST_SHARE:  # the preset keeps base setup costs, so its theta is only the implied ratio
                c.check("Parameter rules", "theta is a published value", prod["setup_theta"].isin(recipe["theta_values"]).all())
                approved = config["approved_values"]["theta_base"]
                c.check("Approved values", "base theta is 1000", (prod["setup_theta"] == approved).all())
    gap = (prod["setup_cost"] - prod["setup_theta"] * prod["unit_production_cost"]).abs().max()
    c.check("Parameter rules", "setup cost = theta x production cost", gap < 0.01, f"largest gap {gap:.4f}")
    gap = (prod["cases_per_hour"] * prod["hours_per_case"] - 1).abs().max()
    c.check("Parameter rules", "production rate and hours per case agree", gap < 1e-3, f"largest gap {gap:.2e}")
    lines = prod.groupby(["node_id", "tightness_c"])["line_hours_per_day"].nunique()
    c.check("Parameter rules", "line hours are plant-level", (lines == 1).all())
    initial = prod.groupby(["node_id", "tightness_c"])["initial_setup"].sum()
    c.check("Parameter rules", "each plant starts set up for exactly one family", (initial == 1).all())
    products = set(t["products"]["product_id"])
    c.check("Parameter rules", "changeover has both directions at each plant", len(change) == t["nodes"]["node_type"].eq("plant").sum() * len(products) * (len(products) - 1))
    c.check("Parameter rules", "no changeover from a family to itself", (change["from_product_id"] != change["to_product_id"]).all())
    if config and "cost_in_case_prices" in config["changeover"]:
        k = config["changeover"]["cost_in_case_prices"]
        hours = config["changeover"]["hours"]
        mean_hours = sum(hours.values()) / len(hours)
        prices = t["market_params"].groupby("product_id")["avg_price_per_case"].agg(["min", "max"])
        worst = 0.0
        for r in change.itertuples():
            ratio = hours[f"{r.from_product_id}->{r.to_product_id}"] / mean_hours
            low, high = prices.loc[r.to_product_id, "min"] * k * ratio, prices.loc[r.to_product_id, "max"] * k * ratio
            worst = max(worst, low - r.changeover_cost - 0.02, r.changeover_cost - high - 0.02)
        c.check("Parameter rules", "changeover cost = case prices of the destination family x direction's hours / mean hours", worst <= 0, f"largest breach {worst:.4f} CU")
        approved = config["approved_values"].get("changeover_cost_in_case_prices")
        c.check("Approved values", "changeover cost uses 10 case prices", approved is not None and k == approved, f"configured {k}, approved {approved}")
    betas = market.groupby("node_id")["fill_rate_target"].nunique()
    c.check("Parameter rules", "fill rate is set per market", (betas == 1).all())
    c.check("Parameter rules", "fill rate is a valid fraction", market["fill_rate_target"].between(0, 1).all())
    c.check("Parameter rules", "overtime pays more than regular time", (labor["overtime_rate"] > labor["regular_rate"]).all())
    c.check("Parameter rules", "max workers is at least crew size", (labor["max_workers"] >= labor["crew_size"]).all())
    c.check("Parameter rules", "availability mask has 7 digits", labor["available_mask"].str.fullmatch(r"[01]{7}").all())

    shift_hours = labor.groupby("node_id")["shift_hours"].sum()
    top = prod.groupby("node_id")["line_hours_per_day"].max()
    c.check("Capacity sizing", "line hours fit within open shifts", (top <= shift_hours.reindex(top.index)).all(), top.round(2).to_dict())
    check_fleet_covers_mean_need(c, t)
    per_node = inv.groupby("node_id")["initial_inventory_cases"].sum()
    storage = nodes.set_index("node_id")["storage_capacity_cases"]
    c.check("Capacity sizing", "initial stock fits in storage", (per_node <= storage.reindex(per_node.index)).all())
    market_ids = set(nodes.loc[nodes["node_type"] == "market", "node_id"])
    upstream = inv[~inv["node_id"].isin(market_ids)]
    c.check("Capacity sizing", "plant and DC opening stock covers safety stock", (upstream["initial_inventory_cases"] >= upstream["safety_stock_cases"]).all())

    scen = t["demand_scenarios"]
    first_scenario = scen[scen["scenario_id"] == scen["scenario_id"].min()]
    day_one = first_scenario[first_scenario["day"] == 1].set_index(["node_id", "product_id"])["forecast_cases"]
    market_rows = inv[inv["node_id"].isin(market_ids)].set_index(["node_id", "product_id"])
    gap = (market_rows["initial_inventory_cases"] - day_one.reindex(market_rows.index)).abs().max()
    c.check("Capacity sizing", "markets open with their day 1 forecast", gap < 1e-6, f"largest gap {gap:.2e}")
    c.check("Capacity sizing", "markets have an ending-stock target", (market_rows["safety_stock_cases"] > 0).all())
    ending = inv.groupby("node_id")["safety_stock_cases"].sum()
    c.check("Capacity sizing", "ending-stock targets fit in storage", (ending <= storage.reindex(ending.index)).all())

    mean_forecast = scen[scen["scenario_id"] == scen["scenario_id"].min()].groupby(["node_id", "day"])["forecast_cases"].sum()
    peak = mean_forecast.groupby("node_id").max()
    dock = nodes.set_index("node_id")["dock_capacity_cases_per_day"]
    c.check("Capacity sizing", "market docks can receive peak forecast day", (peak <= dock.reindex(peak.index)).all())
    if config and config["capacity_sizing"].get("dock_minimum_truckloads"):
        truck = config["fleet"]["truck_capacity_cases"] * config["capacity_sizing"]["dock_minimum_truckloads"]
        receiving = nodes[nodes["node_type"] != "plant"]
        c.check("Approved values", "every receiving site can unload one full truck a day", (receiving["dock_capacity_cases_per_day"] >= truck).all(), f"smallest dock {receiving['dock_capacity_cases_per_day'].min():,.0f}, truck {truck:,.0f}")

    hours = prod[prod["tightness_c"] == prod["tightness_c"].min()]
    forecast_family = scen[scen["scenario_id"] == scen["scenario_id"].min()].groupby("product_id")["forecast_cases"].sum() / 21
    plant_share = 0.5 if config is None else None
    shares = hours["node_id"].map(config["production"]["plant_demand_share"]) if config else plant_share
    need = hours.assign(load=hours["hours_per_case"] * hours["product_id"].map(forecast_family) * shares).groupby("node_id")["load"].sum()
    available = hours.groupby("node_id")["line_hours_per_day"].first()
    c.check("Capacity sizing", "tightest case still covers mean forecast load", (need <= available).all(), (available / need).round(3).to_dict())

    per_case = lanes["cost_per_case"] + lanes["cost_per_trip"] / fleet["truck_capacity_cases"].iloc[0]
    landed = prod["unit_production_cost"].max() + per_case.groupby(lanes["lane_type"]).max().sum()
    if profile == COST_SHARE:
        # This preset exists to make margins thin, so some routes may cost more than a lost sale.
        # It must still be possible to serve every family at a profit by its cheapest route.
        cheapest_lanes = per_case.groupby(lanes["lane_type"]).min().sum()
        cheapest = prod.groupby("product_id")["unit_production_cost"].min() + cheapest_lanes
        lowest_penalty = market.groupby("product_id")["shortage_penalty_per_case"].min()
        c.check("Capacity sizing", "each family can still be served at a profit by its cheapest route", (cheapest < lowest_penalty).all(),
                f"cheapest landed {cheapest.round(2).to_dict()}, lowest penalty {lowest_penalty.round(2).to_dict()}; worst landed {landed:.2f}")
    else:
        c.check("Capacity sizing", "shortage penalty exceeds worst landed cost", (market["shortage_penalty_per_case"] > landed).all(), f"worst landed {landed:.2f}, lowest penalty {market['shortage_penalty_per_case'].min():.2f}")


def run_all(tables, config=None, zip_path=None, profile=BASE):
    c = Checker()
    check_structure(c, tables)
    if len(tables) < len(TABLES):
        return c.results
    check_types_and_missing(c, tables)
    check_keys(c, tables)
    check_node_relationships(c, tables)
    check_lead_times(c, tables, config)
    check_nonnegative(c, tables)
    check_probabilities(c, tables)
    check_horizon(c, tables)
    check_disruptions(c, tables)
    check_demand(c, tables, config, profile)
    check_recipe_and_sizing(c, tables, config, profile)
    if config:
        check_approved_values(c, tables, config)
    if config and zip_path:
        check_raw_agreement(c, tables, config, zip_path)
    return c.results


def write_report(results, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    failed = [r for r in results if not r.passed]
    groups = {}
    for r in results:
        groups.setdefault(r.group, []).append(r)
    lines = ["# Dataset validation report", "", f"**{len(results) - len(failed)} of {len(results)} checks passed; {len(failed)} failed.**", "",
             "| Check group | Passed | Failed |", "|---|---:|---:|"]
    for group, items in groups.items():
        bad = sum(not i.passed for i in items)
        lines.append(f"| {group} | {len(items) - bad} | {bad} |")
    if failed:
        lines += ["", "## Failed checks", "", "| Group | Check | Detail |", "|---|---|---|"]
        lines += [f"| {r.group} | {r.name} | {r.detail} |" for r in failed]
    lines += ["", "## Key values reported by checks", "", "| Check | Value |", "|---|---|"]
    for r in results:
        if r.passed and r.detail and r.group in ("Demand consistency", "Lead times", "Capacity sizing", "Scenario probabilities", "Node relationships") and "matches raw" not in r.name:
            lines.append(f"| {r.name} | {r.detail} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
