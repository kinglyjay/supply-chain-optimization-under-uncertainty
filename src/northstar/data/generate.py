"""Build all 13 CSV files plus a metadata manifest."""
import hashlib
import json
from pathlib import Path

import pandas as pd

from . import demand, m5, parameters
from .schema import BY_NAME, TABLES


def load_config(root):
    with open(Path(root) / "config" / "data_config.json", encoding="utf-8") as handle:
        return json.load(handle)


def build_tables(config, zip_path):
    """Return every table and the calibration details. Performs no file writing."""
    actual = m5.file_md5(zip_path)
    if actual != config["m5_sha_md5"]:
        raise ValueError(f"M5 archive checksum mismatch: {actual}")

    origin = config["horizon"]["m5_origin_index"]
    periods = config["horizon"]["periods"]
    product_ids = [p["product_id"] for p in config["products"]]

    sales, raw_calendar = m5.read_sales_and_calendar(zip_path)
    prices_raw = m5.read_prices(zip_path)
    calendar = m5.build_calendar(raw_calendar, sales, origin)

    history = m5.aggregate_demand(sales, calendar, config)
    history["demand_cases"] = (history["m5_units"] / config["m5_units_per_case"]).round(6)
    history["split"] = (history["day"] > 0).map({False: "train", True: "holdout"})
    train_only = history[history["split"] == "train"].copy()
    closure_flags = demand.flag_closures(train_only, config["forecast"]["closure_threshold_of_median"])
    history["is_closure"] = 0
    history.loc[train_only.index, "is_closure"] = closure_flags
    history = history[["node_id", "product_id", "day", "m5_units", "demand_cases", "split", "is_closure"]]

    snap_map = demand.snap_columns(config)
    forecasts, dow_indices, snap_uplifts = demand.point_forecasts(history, calendar, config["forecast"], snap_map)
    errors = demand.backtest_errors(history, calendar, config["forecast"], periods, snap_map)
    calibration, curves = demand.calibrate_error_model(errors, product_ids, config["forecast"], periods)
    scenarios = demand.generate_scenarios(forecasts, calibration, product_ids, config)
    empirical_scenarios = demand.generate_scenarios(forecasts, demand.empirical_calibration(calibration), product_ids, config)

    plants = [n["node_id"] for n in config["nodes"] if n["node_type"] == "plant"]
    disruptions = demand.generate_disruptions(config, plants)

    window = config["forecast"]["dow_window_days"]
    mean_demand = parameters.mean_train_demand(history, window)
    lanes = parameters.build_lanes(config)
    production = parameters.build_production(config, mean_demand)
    fleet, truck_days_need = parameters.build_fleet(config, lanes, mean_demand)
    prices = m5.sales_weighted_prices(sales, calendar, prices_raw, config, window)

    products = pd.DataFrame(
        [(p["product_id"], p["family_name"], p["m5_category"], config["m5_units_per_case"]) for p in config["products"]],
        columns=["product_id", "family_name", "m5_category", "m5_units_per_case"],
    )
    tables = {
        "nodes": parameters.build_nodes(config, lanes, mean_demand),
        "products": products,
        "calendar": calendar,
        "demand_history": history,
        "demand_scenarios": scenarios,
        "lanes": lanes,
        "production_params": production,
        "changeover": None,  # filled below, once family prices exist
        "inventory_params": parameters.build_inventory(config, lanes, history, mean_demand, forecasts),
        "labor": parameters.build_labor(config),
        "fleet": fleet,
        "market_params": parameters.build_market_params(config, prices),
        "disruptions": disruptions,
    }
    tables["changeover"] = parameters.build_changeover(config, parameters.family_prices(tables["market_params"], mean_demand))
    realistic_production, realistic_changeover, realistic_inventory, family_prices = parameters.build_realistic_cost_preset(
        config, production, tables["inventory_params"], tables["market_params"], mean_demand
    )
    extras = {
        "presets": {
            "realistic_costs": {
                "production_params": realistic_production,
                "changeover": realistic_changeover,
                "inventory_params": realistic_inventory,
            },
            "empirical_error_growth": {"demand_scenarios": empirical_scenarios},
            "cost_share_70": {"production_params": parameters.build_cost_share_preset(config, production, family_prices)},
        },
        "family_prices": family_prices.round(4).to_dict(),
        "snap_uplifts": snap_uplifts,
        "calibration": calibration,
        "error_curves": curves,
        "dow_indices": dow_indices,
        "mean_truck_days_need": truck_days_need,
        "nearest_dc": parameters.nearest_dc(lanes),
    }
    return tables, extras


def write_tables(tables, extras, config, final_dir, metadata_dir, sensitivity_dir=None):
    final_dir, metadata_dir = Path(final_dir), Path(metadata_dir)
    sensitivity_dir = Path(sensitivity_dir) if sensitivity_dir else metadata_dir.parent / "sensitivity"
    preset_files = {}
    for preset, overrides in extras["presets"].items():
        folder = sensitivity_dir / preset
        folder.mkdir(parents=True, exist_ok=True)
        for name, frame in overrides.items():
            path = folder / BY_NAME[name].filename
            frame[BY_NAME[name].column_names].to_csv(path, index=False, lineterminator="\n")
            preset_files[f"{preset}/{path.name}"] = hashlib.sha256(path.read_bytes()).hexdigest()
    final_dir.mkdir(parents=True, exist_ok=True)
    metadata_dir.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for table in TABLES:
        frame = tables[table.name][BY_NAME[table.name].column_names]
        path = final_dir / table.filename
        frame.to_csv(path, index=False, lineterminator="\n")
        hashes[table.filename] = {"rows": len(frame), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    extras["error_curves"].to_csv(metadata_dir / "forecast_error_curves.csv", index=False, lineterminator="\n")
    extras["dow_indices"].to_csv(metadata_dir / "dow_indices.csv", index=False, lineterminator="\n")
    extras["snap_uplifts"].to_csv(metadata_dir / "snap_uplifts.csv", index=False, lineterminator="\n")
    manifest = {
        "family_prices_per_case": extras["family_prices"],
        "preset_files": preset_files,
        "seed": config["seed"],
        "m5_md5": config["m5_sha_md5"],
        "calibration": extras["calibration"],
        "mean_truck_days_need": extras["mean_truck_days_need"],
        "nearest_dc_sizing_rule": extras["nearest_dc"],
        "files": hashes,
    }
    with open(metadata_dir / "generation_manifest.json", "w", encoding="utf-8", newline="\n") as handle:
        json.dump(manifest, handle, indent=2, sort_keys=True)
    return manifest
