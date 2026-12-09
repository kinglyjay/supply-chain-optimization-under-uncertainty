"""LP tests. Run from the project root with the project environment:

    .venv\\Scripts\\python.exe -m unittest discover -s tests

The fault-injection tests prove each validation check can fail.
"""
import copy
import sys
import unittest
from pathlib import Path

import pyomo.environ as pyo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from northstar import assumptions  # noqa: E402
from northstar.data import generate  # noqa: E402
from northstar.lp import data as lp_data, examples, model, results, solver, validation  # noqa: E402

CONFIG = generate.load_config(ROOT)


def solve_instance(inst):
    m = model.build_model(inst)
    report = solver.solve(m)
    return m, report


class HandExamples(unittest.TestCase):
    def test_every_example_matches_its_hand_answer(self):
        for ex in examples.all_examples():
            with self.subTest(ex.name):
                m, report = solve_instance(ex.instance)
                self.assertEqual(report.status, ex.expected_status)
                if ex.expected_objective is None:
                    continue
                self.assertAlmostEqual(report.objective, ex.expected_objective, places=6)
                variables = {"make": m.make, "ship": m.ship, "stock": m.stock, "short": m.short}
                if ex.instance.options.overtime:
                    variables["overtime"] = m.overtime
                for (kind, key), expected in ex.expected_values.items():
                    self.assertAlmostEqual(pyo.value(variables[kind][key]), expected, places=6, msg=f"{kind}{key}")
                sol = results.extract(m, ex.instance, report)
                _, _, failed = validation.summarize(validation.validate_solution(ex.instance, sol))
                self.assertEqual([], [c.name for c in failed])

    def test_late_shipments_do_not_exist_as_variables(self):
        ex = examples.all_examples()[0]
        m, _ = solve_instance(ex.instance)
        for lane_id in ex.instance.lanes:
            self.assertNotIn((lane_id, "F", ex.instance.horizon), m.ship.index_set())


class AssumptionRegister(unittest.TestCase):
    def test_every_assumption_has_a_reason_validation_and_level(self):
        register = assumptions.load_register(ROOT)
        rows = assumptions.all_rows(register)
        self.assertGreater(len(rows), 50)
        ids = [row["id"] for _, row in rows]
        self.assertEqual(len(ids), len(set(ids)))
        for _, row in rows:
            for field in ("assumption", "why", "validation", "status", "impact"):
                self.assertTrue(row[field].strip(), f"{row['id']} has no {field}")
            self.assertIn(row["level"], register["levels"], row["id"])


class FullInstance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inst = lp_data.load_instance(ROOT, CONFIG)
        cls.m, cls.report = solve_instance(cls.inst)
        cls.sol = results.extract(cls.m, cls.inst, cls.report)

    def groups_failed(self, sol):
        _, _, failed = validation.summarize(validation.validate_solution(self.inst, sol))
        return {c.group for c in failed}

    def fresh(self):
        return copy.deepcopy(self.sol)

    def test_base_case_is_optimal_and_valid(self):
        self.assertEqual(self.report.status, "optimal")
        self.assertEqual(set(), self.groups_failed(self.sol))

    def test_no_market_stock_and_empty_pipeline_is_infeasible(self):
        inst = lp_data.load_instance(ROOT, CONFIG, lp_data.LPOptions(), initial_pipeline="empty")
        _, report = solve_instance(inst)
        self.assertEqual(report.status, "infeasible")

    def test_previous_base_case_still_gives_the_same_answer(self):
        """Regression: the earlier Task 2 version must reproduce its result exactly."""
        inst = lp_data.load_instance(ROOT, CONFIG, lp_data.LPOptions(), initial_pipeline="day1_forecast_from_nearest_dc")
        _, report = solve_instance(inst)
        self.assertAlmostEqual(report.objective, 289562.18, places=1)

    def test_truck_cost_per_case_matches_hand_calculation(self):
        lane = self.inst.lanes["D1-M1"]
        self.assertAlmostEqual(lane.unit_cost, 0.25 + 1220.47 / 1000, places=6)

    def test_ending_stock_and_opening_market_stock_are_applied(self):
        self.assertGreater(sum(self.inst.ending_stock[m, f] for m in self.inst.markets for f in self.inst.families), 0)
        end = self.sol.inventory.query("day == 21").set_index(["node_id", "product_id"])["cases"]
        for key, target in self.inst.ending_stock.items():
            self.assertGreaterEqual(end[key], target - 1e-6)
        self.assertEqual(self.inst.initial_pipeline, {})

    def test_detects_ending_stock_breach(self):
        sol = self.fresh()
        rows = (sol.inventory["day"] == 21) & (sol.inventory["node_id"] == "M1")
        sol.inventory.loc[rows, "cases"] = 0.0
        self.assertIn("Ending stock", self.groups_failed(sol))

    def test_simplex_and_interior_point_agree(self):
        m = model.build_model(self.inst)
        ipm = solver.solve(m, method="ipm")
        self.assertAlmostEqual(ipm.objective / self.report.objective, 1.0, places=6)

    def test_detects_lost_inventory(self):
        sol = self.fresh()
        sol.inventory.loc[0, "cases"] += 50
        self.assertIn("Inventory conservation", self.groups_failed(sol))

    def test_detects_negative_production(self):
        sol = self.fresh()
        sol.production.loc[0, "cases"] = -5
        self.assertIn("Non-negativity", self.groups_failed(sol))

    def test_detects_capacity_breach(self):
        sol = self.fresh()
        sol.production.loc[0, "cases"] = 1e6
        self.assertIn("Capacity", self.groups_failed(sol))

    def test_detects_early_arrival(self):
        sol = self.fresh()
        sol.shipments.loc[sol.shipments["cases"].idxmax(), "arrival_day"] -= 1
        self.assertIn("Transportation timing", self.groups_failed(sol))

    def test_detects_shipment_arriving_after_horizon(self):
        sol = self.fresh()
        late = sol.shipments.iloc[[0]].copy()
        late["ship_day"], late["arrival_day"], late["cases"] = 21, 22, 10.0
        sol.shipments = sol.shipments._append(late, ignore_index=True)
        self.assertIn("Transportation timing", self.groups_failed(sol))

    def test_detects_unserved_demand(self):
        sol = self.fresh()
        row = sol.shortages["shortage"].idxmin()
        sol.shortages.loc[row, "shortage"] += 5
        self.assertIn("Demand satisfaction", self.groups_failed(sol))

    def test_detects_fill_rate_breach(self):
        sol = self.fresh()
        sol.shortages["shortage"] = sol.shortages["demand"] * 0.5
        self.assertIn("Fill rate", self.groups_failed(sol))

    def test_detects_non_optimal_status(self):
        sol = self.fresh()
        sol.status = "maxTimeLimit"
        self.assertIn("Solver", self.groups_failed(sol))

    def test_detects_wrong_objective(self):
        sol = self.fresh()
        sol.objective += 100
        self.assertIn("Objective", self.groups_failed(sol))


if __name__ == "__main__":
    unittest.main()
