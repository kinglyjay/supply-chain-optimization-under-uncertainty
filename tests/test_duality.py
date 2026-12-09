"""Duality tests. Expected values in HandDuals were worked out by hand before solving."""
import copy
import sys
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from northstar.data import generate  # noqa: E402
from northstar.lp import data as lp_data, duality, examples, sensitivity  # noqa: E402

CONFIG = generate.load_config(ROOT)


def example(prefix):
    return next(e for e in examples.all_examples() if e.name.startswith(prefix))


def duals_of(prefix):
    inst = example(prefix).instance
    lp = duality.solve_primal(inst)
    return inst, lp, duality.extract_duals(lp, inst)


class HandDuals(unittest.TestCase):
    def test_e1_extra_hours_are_worth_the_penalty_less_the_cost_of_serving(self):
        # Day 2: 100 penalty avoided - 6 to make and move = 94.
        # Day 1: the case also waits a day at the plant (1 CU), so 93.
        _, _, d = duals_of("E1 ")
        self.assertAlmostEqual(d["mu"]["P", 2], 94.0, places=6)
        self.assertAlmostEqual(d["mu"]["P", 1], 93.0, places=6)
        self.assertAlmostEqual(d["lam"]["M", "F", 4], 100.0, places=6)

    def test_e3b_fill_rate_price_is_serving_cost_less_penalty(self):
        _, _, d = duals_of("E3b")
        self.assertAlmostEqual(d["phi"]["M"], 5.0, places=6)  # 6 to serve - 1 penalty

    def test_e7_ending_stock_price_is_full_cost_of_one_more_case(self):
        _, _, d = duals_of("E7")
        self.assertAlmostEqual(d["eps"]["D", "F"], 6.0, places=6)  # 3 make + 1 ship + 2 hold

    def test_e9_extra_hour_saves_the_overtime_price(self):
        _, _, d = duals_of("E9")
        self.assertAlmostEqual(d["mu"]["P", 1], 5.0, places=6)

    def test_e10_dock_price_is_penalty_less_cost_of_serving(self):
        _, _, d = duals_of("E10")
        self.assertAlmostEqual(d["delta"]["M", 3], 94.0, places=6)  # 100 - 6

    def test_strong_duality_and_slackness_on_every_feasible_example(self):
        for ex in examples.all_examples():
            if ex.expected_objective is None:
                continue
            with self.subTest(ex.name):
                lp = duality.solve_primal(ex.instance)
                d = duality.extract_duals(lp, ex.instance)
                checks, values = duality.verify(ex.instance, lp, d)
                self.assertEqual([], [c for c in checks if not c[1]])
                self.assertAlmostEqual(values["dual_lp"], ex.expected_objective, places=5)

    def test_infeasible_primal_means_the_dual_is_not_optimal(self):
        status, value, _ = duality.solve_dual(example("E5").instance)
        self.assertIsNone(value, status)


class FullLP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inst = lp_data.load_instance(ROOT, CONFIG)
        cls.lp = duality.solve_primal(cls.inst)
        cls.d = duality.extract_duals(cls.lp, cls.inst)
        cls.checks, cls.values = duality.verify(cls.inst, cls.lp, cls.d)

    def test_primal_dual_verification_passes(self):
        self.assertEqual([], [c for c in self.checks if not c[1]])

    def test_a_wrong_sign_is_detected(self):
        wrong = copy.deepcopy(self.d)
        key = max(wrong["mu"], key=wrong["mu"].get)
        self.assertGreater(wrong["mu"][key], 0)
        wrong["mu"][key] = -wrong["mu"][key]
        checks, _ = duality.verify(self.inst, self.lp, wrong)
        self.assertTrue([c for c in checks if not c[1]])

    def test_an_invented_shadow_price_is_detected(self):
        wrong = copy.deepcopy(self.d)
        wrong["phi"]["M1"] = 10.0  # the fill-rate limit isn't binding, so this must fail
        checks, _ = duality.verify(self.inst, self.lp, wrong)
        self.assertTrue([c for c in checks if not c[1]])

    def test_shadow_prices_match_re_solves(self):
        lp = duality.solve_primal(self.inst)
        d = duality.extract_duals(lp, self.inst)
        tested = 0
        for (p, t), mu in d["mu"].items():
            if mu > 1e-6:
                left, right = duality.row_slope(lp, lp.row(lp.model.capacity[p, t]), 0.001)
                self.assertLessEqual(left - 1e-4, -mu)
                self.assertLessEqual(-mu, right + 1e-4)
                tested += 1
        self.assertGreater(tested, 0)

    def test_ranging_end_points_match_re_solves(self):
        lp = duality.solve_primal(self.inst)
        d = duality.extract_duals(lp, self.inst)
        rows, _, _ = sensitivity.ranging_tables(lp)
        (plant, day), _ = max(d["mu"].items(), key=lambda kv: kv[1])
        row = rows[rows["constraint"] == f"capacity[{plant},{day}]"].iloc[0]
        self.assertLess(row["range_low"], row["limit"])
        self.assertGreater(row["range_high"], row["limit"])
        h = lp.highs
        index = lp.row(lp.model.capacity[plant, day])
        data = h.getLp()
        lower, upper = data.row_lower_[index], data.row_upper_[index]
        for value, expected in ((row["range_low"], row["objective_at_low"]), (row["range_high"], row["objective_at_high"])):
            h.changeRowBounds(index, lower, value)
            h.run()
            self.assertAlmostEqual(h.getInfo().objective_function_value, expected, places=4)
        h.changeRowBounds(index, lower, upper)

    def test_cost_change_within_prediction_for_a_small_step(self):
        for parameter in ("holding", "transport"):
            base = sensitivity.measure(self.inst, self.lp)
            test = sensitivity.scaled(self.inst, parameter, 1.0001)
            lp = duality.solve_primal(test)
            predicted = self.lp.objective + sensitivity.first_order_change(self.inst, base, self.d, parameter, 1.0001)
            self.assertAlmostEqual(lp.objective, predicted, delta=5.0)

    def test_scaling_changes_only_the_named_parameter(self):
        test = sensitivity.scaled(self.inst, "demand", 1.1)
        self.assertEqual(test.line_hours, self.inst.line_hours)
        self.assertAlmostEqual(test.demand["M1", "F1", 5], self.inst.demand["M1", "F1", 5] * 1.1)

    def test_capacity_prices_vanish_without_the_ending_stock_rule(self):
        options = replace(lp_data.base_options(CONFIG), ending_stock=False)
        inst = lp_data.load_instance(ROOT, CONFIG, options)
        d = duality.extract_duals(duality.solve_primal(inst), inst)
        self.assertLess(max(d["mu"].values()), 1e-6)

    def test_extra_demand_is_lost_only_on_day_one(self):
        test = sensitivity.scaled(self.inst, "demand", 1.1)
        r = sensitivity.measure(test, duality.solve_primal(test))
        self.assertGreater(r["lost"], 0)
        self.assertAlmostEqual(r["lost"], r["lost_day_one"], places=4)

    def test_fill_rate_price_appears_when_the_penalty_is_low(self):
        test = sensitivity.scaled(self.inst, "shortage", 0.1)
        d = duality.extract_duals(duality.solve_primal(test), test)
        self.assertGreater(min(d["phi"].values()), 0)
        self.assertEqual(max(self.d["phi"].values()), 0)

    def test_more_capacity_never_costs_more(self):
        low = duality.solve_primal(replace(self.inst, line_hours={p: v * 0.9 for p, v in self.inst.line_hours.items()}))
        high = duality.solve_primal(replace(self.inst, line_hours={p: v * 1.1 for p, v in self.inst.line_hours.items()}))
        self.assertGreaterEqual(low.objective, self.lp.objective - 1e-6)
        self.assertLessEqual(high.objective, self.lp.objective + 1e-6)


if __name__ == "__main__":
    unittest.main()
