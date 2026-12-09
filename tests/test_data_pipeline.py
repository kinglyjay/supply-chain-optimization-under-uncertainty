"""Tests for the data pipeline. Run from the project root:

    python -m unittest discover -s tests -v

The fault-injection tests prove each validator check can actually fail, which a
passing run on clean data cannot show.
"""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from northstar.data import demand, generate, validate  # noqa: E402

CONFIG = generate.load_config(ROOT)
FINAL = ROOT / CONFIG["paths"]["final_dir"]


def failures(tables):
    return [r for r in validate.run_all(tables, CONFIG) if not r.passed]


class FaultInjection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.clean = validate.load_tables(FINAL)

    def tables(self):
        return {name: frame.copy() for name, frame in self.clean.items()}

    def assert_detected(self, tables, group):
        groups = {r.group for r in failures(tables)}
        self.assertIn(group, groups, f"Expected a failure in '{group}', found {groups}")

    def test_clean_data_passes(self):
        self.assertEqual([], [(r.group, r.name) for r in failures(self.tables())])

    def test_missing_value(self):
        t = self.tables()
        t["lanes"].loc[0, "cost_per_trip"] = np.nan
        self.assert_detected(t, "Missing values")

    def test_duplicate_key(self):
        t = self.tables()
        t["lanes"] = pd.concat([t["lanes"], t["lanes"].iloc[[0]]], ignore_index=True)
        self.assert_detected(t, "Duplicate keys")

    def test_orphan_foreign_key(self):
        t = self.tables()
        t["inventory_params"].loc[0, "node_id"] = "X9"
        self.assert_detected(t, "Foreign keys")

    def test_invalid_node_relationship(self):
        t = self.tables()
        t["lanes"].loc[0, "dest_node_id"] = "M1"
        self.assert_detected(t, "Node relationships")

    def test_demand_at_a_plant(self):
        t = self.tables()
        t["market_params"].loc[0, "node_id"] = "P1"
        self.assert_detected(t, "Node relationships")

    def test_invalid_lead_time(self):
        t = self.tables()
        t["lanes"].loc[0, "lead_time_days"] = 3
        self.assert_detected(t, "Lead times")

    def test_negative_cost(self):
        t = self.tables()
        t["lanes"].loc[0, "cost_per_trip"] = -5.0
        self.assert_detected(t, "Negative values")

    def test_negative_capacity(self):
        t = self.tables()
        t["nodes"].loc[0, "storage_capacity_cases"] = -1.0
        self.assert_detected(t, "Negative values")

    def test_probabilities_do_not_sum_to_one(self):
        t = self.tables()
        t["demand_scenarios"].loc[t["demand_scenarios"]["scenario_id"] == 1, "probability"] = 0.5
        self.assert_detected(t, "Scenario probabilities")

    def test_inconsistent_probability_within_scenario(self):
        t = self.tables()
        t["demand_scenarios"].loc[0, "probability"] = 0.9
        self.assert_detected(t, "Scenario probabilities")

    def test_demand_scaling_broken(self):
        t = self.tables()
        t["demand_history"].loc[0, "demand_cases"] += 100
        self.assert_detected(t, "Demand consistency")

    def test_scenario_row_missing(self):
        t = self.tables()
        t["demand_scenarios"] = t["demand_scenarios"].iloc[1:].reset_index(drop=True)
        self.assert_detected(t, "Demand consistency")

    def test_flat_forecast_error_is_rejected(self):
        t = self.tables()
        t["demand_scenarios"]["error_sigma_log"] = 0.12
        self.assert_detected(t, "Demand consistency")

    def test_horizon_too_short(self):
        t = self.tables()
        t["calendar"] = t["calendar"][t["calendar"]["day"] < 21].reset_index(drop=True)
        self.assert_detected(t, "21-day horizon")

    def test_outage_too_long(self):
        t = self.tables()
        t["disruptions"].loc[0, "duration_days"] = 6
        self.assert_detected(t, "Disruptions")

    def test_outage_past_horizon(self):
        t = self.tables()
        t["disruptions"].loc[0, "end_day"] = 25
        self.assert_detected(t, "21-day horizon")

    def test_setup_cost_breaks_recipe(self):
        t = self.tables()
        t["production_params"].loc[0, "setup_cost"] = 1.0
        self.assert_detected(t, "Parameter rules")

    def test_undersized_fleet(self):
        t = self.tables()
        t["fleet"].loc[0, "fleet_size_trucks"] = 1
        self.assert_detected(t, "Capacity sizing")

    def test_fleet_differs_from_approved_value(self):
        t = self.tables()
        t["fleet"].loc[0, "fleet_size_trucks"] = 25
        self.assert_detected(t, "Approved values")

    def test_plants_too_far_apart_on_unit_cost(self):
        t = self.tables()
        prod = t["production_params"]
        prod.loc[(prod["node_id"] == "P1") & (prod["product_id"] == "F1"), "unit_production_cost"] = 1.0
        prod.loc[(prod["node_id"] == "P2") & (prod["product_id"] == "F1"), "unit_production_cost"] = 9.0
        self.assert_detected(t, "Parameter rules")

    def test_lost_outage_combination(self):
        t = self.tables()
        t["disruptions"].loc[0, "duration_days"] = t["disruptions"].loc[1, "duration_days"]
        t["disruptions"].loc[0, "node_id"] = t["disruptions"].loc[1, "node_id"]
        self.assert_detected(t, "Approved values")


class Presets(unittest.TestCase):
    def test_presets_pass_their_own_checks(self):
        for preset in CONFIG["sensitivity_presets"]:
            tables = validate.load_preset(FINAL, ROOT / CONFIG["paths"]["sensitivity_dir"], preset)
            bad = [(r.group, r.name) for r in validate.run_all(tables, CONFIG, None, preset) if not r.passed]
            self.assertEqual([], bad, preset)

    def test_empirical_preset_changes_only_scenario_demand(self):
        base = validate.load_tables(FINAL)["demand_scenarios"]
        other = validate.load_tables(ROOT / CONFIG["paths"]["sensitivity_dir"] / "empirical_error_growth")["demand_scenarios"]
        np.testing.assert_array_equal(base["forecast_cases"], other["forecast_cases"])
        self.assertFalse(np.allclose(base["demand_cases"], other["demand_cases"]))

    def test_realistic_preset_holding_follows_price(self):
        tables = validate.load_preset(FINAL, ROOT / CONFIG["paths"]["sensitivity_dir"], "realistic_costs")
        inv = tables["inventory_params"].groupby("product_id")["holding_cost_per_case_day"].nunique()
        self.assertTrue((inv == 1).all())
        base = validate.load_tables(FINAL)["production_params"]
        np.testing.assert_array_equal(base["unit_production_cost"], tables["production_params"]["unit_production_cost"])


class Snap(unittest.TestCase):
    def test_horizon_flags_drive_forecast_by_the_uplift(self):
        t = validate.load_tables(FINAL)
        hist, cal = t["demand_history"], t["calendar"]
        snap_map = demand.snap_columns(CONFIG)
        with_snap, _, uplifts = demand.point_forecasts(hist, cal, CONFIG["forecast"], snap_map)
        flat = cal.copy()
        for column in set(snap_map.values()):
            flat.loc[flat["day"] > 0, column] = 0
        without, _, _ = demand.point_forecasts(hist, flat, CONFIG["forecast"], snap_map)
        ratio = with_snap["forecast_cases"] / without["forecast_cases"]
        merged = with_snap.assign(ratio=ratio).merge(cal[["day", *set(snap_map.values())]], on="day").merge(uplifts, on=["node_id", "product_id"])
        flags = merged.apply(lambda r: r[r["snap_column"]], axis=1)
        np.testing.assert_allclose(merged["ratio"], merged["snap_uplift"] ** flags)
        self.assertTrue((uplifts["snap_uplift"] > 1).any())


class NoHoldoutLeakage(unittest.TestCase):
    """Changing holdout demand must change neither forecasts nor error calibration."""

    def test_forecast_and_calibration_ignore_holdout(self):
        t = validate.load_tables(FINAL)
        hist, cal = t["demand_history"], t["calendar"]
        changed = hist.copy()
        changed.loc[changed["split"] == "holdout", "demand_cases"] *= 50
        cfg = CONFIG["forecast"]
        periods = CONFIG["horizon"]["periods"]
        products = [p["product_id"] for p in CONFIG["products"]]
        snap_map = demand.snap_columns(CONFIG)
        base_f, _, base_u = demand.point_forecasts(hist, cal, cfg, snap_map)
        new_f, _, new_u = demand.point_forecasts(changed, cal, cfg, snap_map)
        pd.testing.assert_frame_equal(base_f, new_f)
        pd.testing.assert_frame_equal(base_u, new_u)
        base_c, _ = demand.calibrate_error_model(demand.backtest_errors(hist, cal, cfg, periods, snap_map), products, cfg, periods)
        new_c, _ = demand.calibrate_error_model(demand.backtest_errors(changed, cal, cfg, periods, snap_map), products, cfg, periods)
        self.assertEqual(base_c, new_c)


class Reproducibility(unittest.TestCase):
    @unittest.skipUnless((ROOT / CONFIG["paths"]["m5_zip"]).exists(), "needs the raw M5 archive in data/raw/m5 (see README)")
    def test_same_seed_gives_identical_files(self):
        with tempfile.TemporaryDirectory() as folder:
            tables, extras = generate.build_tables(CONFIG, ROOT / CONFIG["paths"]["m5_zip"])
            generate.write_tables(tables, extras, CONFIG, Path(folder) / "final", Path(folder) / "meta", Path(folder) / "sens")
            for path in sorted((Path(folder) / "final").glob("*.csv")):
                fresh = hashlib.sha256(path.read_bytes()).hexdigest()
                stored = hashlib.sha256((FINAL / path.name).read_bytes()).hexdigest()
                self.assertEqual(fresh, stored, path.name)

    def test_first_twenty_scenarios_survive_reduction(self):
        t = validate.load_tables(FINAL)
        config = {**CONFIG, "scenarios": {**CONFIG["scenarios"], "count": 20}}
        forecasts = t["demand_scenarios"].query("scenario_id == 1")[["node_id", "product_id", "day", "forecast_cases"]]
        import json

        with open(ROOT / CONFIG["paths"]["metadata_dir"] / "generation_manifest.json", encoding="utf-8") as handle:
            calibration = json.load(handle)["calibration"]
        products = [p["product_id"] for p in CONFIG["products"]]
        small = demand.generate_scenarios(forecasts, calibration, products, config)
        full = t["demand_scenarios"].query("scenario_id <= 20").reset_index(drop=True)
        self.assertEqual(sorted(small["scenario_id"].unique()), list(range(1, 21)))
        np.testing.assert_allclose(small["demand_cases"].to_numpy(), full["demand_cases"].to_numpy(), atol=0.02)


if __name__ == "__main__":
    unittest.main()
