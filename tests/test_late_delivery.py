"""Additional Task 1: late delivery and customer churn. Answers were worked out by hand first.

Tiny network (as in Task 5): plant P, DC D, market M, families A and B, lanes of 1 day. Making and moving
a case costs 3 + 1 + 2 = 6, and goods made on day 1 reach the market on day 3. Late-delivery settings
here: penalties 0, 2, 4, 7; churn 0, 2%, 5%, 12%; CLV 100 per case. So a case costs 0 extra on time,
4 at 1 day late, 9 at 2 days and 19 at 3 days.
"""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pyomo.environ as pyo  # noqa: E402

from northstar.data import generate  # noqa: E402
from northstar.integrated import examples as int_examples, model as int_model, results as int_results, validation as int_validation  # noqa: E402
from northstar.lp import data as lp_data, model as lp_model, results as lp_results, solver as lp_solver, validation as lp_validation  # noqa: E402
from northstar.lp.data import LateDelivery  # noqa: E402
from northstar.milp import bounds, data as milp_data, examples as milp_examples, model as milp_model, results as milp_results, solver as milp_solver, validation as milp_validation  # noqa: E402
from northstar.milp.examples import A, B  # noqa: E402

PENALTY, CHURN, CLV = (0.0, 2.0, 4.0, 7.0), (0.0, 0.02, 0.05, 0.12), 100.0


def tiny(horizon, demand, late=True, capacity=100.0, penalty=100.0, beta=0.0, trucks=False):
    base = milp_examples.tiny_instance(horizon, demand, capacity=capacity, penalty=penalty)
    options = replace(base.options, market_stock=True, trip_cost_share=False)
    inst = replace(base, options=options, fill_rate={"M": beta},
                   holding_cost={**base.holding_cost, ("M", A): 0.0, ("M", B): 0.0},
                   storage={**base.storage, "M": 1000.0})
    if late:
        inst = replace(inst, options=replace(inst.options, late_delivery=True),
                       late=LateDelivery(3, PENALTY, CHURN, {("M", f): CLV for f in (A, B)}))
    return inst


def solve(inst):
    m = lp_model.build_model(inst)
    report = lp_solver.solve(m)
    return m, report, (lp_results.extract(m, inst, report) if report.is_optimal else None)


def failed(inst, sol):
    return [c.name for c in lp_validation.validate_solution(inst, sol) if not c.passed]


def delivered(sol, delay):
    return float(sol.deliveries.query("delay == @delay")["cases"].sum())


class HandExamples(unittest.TestCase):
    def test_on_time_delivery_has_no_late_cost(self):
        inst = tiny(3, {(A, 3): 10})
        _, report, sol = solve(inst)
        self.assertAlmostEqual(report.objective, 60.0)
        self.assertAlmostEqual(sol.costs["late delivery"], 0.0)
        self.assertAlmostEqual(sol.costs["expected churn"], 0.0)
        self.assertAlmostEqual(delivered(sol, 0), 10.0)

    def test_one_day_late(self):
        # Due day 2, nothing can arrive before day 3: 10 x 6 + 10 x 2 penalty + 10 x 2% x 100 churn = 100.
        _, report, sol = solve(tiny(4, {(A, 2): 10}))
        self.assertAlmostEqual(report.objective, 100.0)
        self.assertAlmostEqual(delivered(sol, 1), 10.0)
        self.assertAlmostEqual(sol.costs["late delivery"], 20.0)
        self.assertAlmostEqual(sol.costs["expected churn"], 20.0)

    def test_two_days_late(self):
        # Due day 1: 10 x 6 + 10 x 4 + 10 x 5% x 100 = 150.
        _, report, sol = solve(tiny(4, {(A, 1): 10}))
        self.assertAlmostEqual(report.objective, 150.0)
        self.assertAlmostEqual(delivered(sol, 2), 10.0)
        self.assertAlmostEqual(sol.costs["late delivery"], 40.0)
        self.assertAlmostEqual(sol.costs["expected churn"], 50.0)

    def test_three_days_late(self):
        # 20 due day 1, 10 a day: day 1's batch is 2 days late (150), day 2's is 3 days late:
        # 10 x 6 + 10 x 7 + 10 x 12% x 100 = 250. Total 400.
        _, report, sol = solve(tiny(5, {(A, 1): 20}, capacity=10.0))
        self.assertAlmostEqual(report.objective, 400.0)
        self.assertAlmostEqual(delivered(sol, 3), 10.0)
        self.assertAlmostEqual(sol.costs["late delivery"], 10 * 4 + 10 * 7)
        self.assertAlmostEqual(sol.costs["expected churn"], 10 * 5 + 10 * 12)

    def test_lost_beyond_what_late_delivery_is_worth(self):
        # Same, penalty 20: 2 days late costs 6 + 9 = 15 < 20, so 10 go late; 3 days late would cost
        # 6 + 19 = 25 > 20, so the other 10 are lost. 150 + 10 x 20 = 350.
        _, report, sol = solve(tiny(6, {(A, 1): 20}, capacity=10.0, penalty=20.0))
        self.assertAlmostEqual(report.objective, 350.0)
        self.assertAlmostEqual(sol.costs["shortage"], 200.0)  # the lost-sales penalty covers only the 10 lost
        self.assertAlmostEqual(sol.shortages["shortage"].sum(), 10.0)
        self.assertAlmostEqual(delivered(sol, 2), 10.0)

    def test_end_of_horizon_backlog_is_served_by_late_shipments(self):
        # 2-day horizon, 10 due on day 2: made day 1, at the DC day 2, shipped day 2, arrives day 3 = 1 day late.
        inst = tiny(2, {(A, 2): 10})
        _, report, sol = solve(inst)
        self.assertAlmostEqual(report.objective, 100.0)
        self.assertEqual(int(sol.deliveries.query("cases > 0")["delivery_day"].iloc[0]), 3)
        self.assertEqual([], failed(inst, sol))
        # Without late delivery, the same demand can only be lost.
        self.assertAlmostEqual(solve(tiny(2, {(A, 2): 10}, late=False))[1].objective, 1000.0)


class Accounting(unittest.TestCase):
    def test_every_unit_counted_once(self):
        inst = tiny(6, {(A, 1): 20, (B, 4): 7, (A, 5): 3}, capacity=10.0, penalty=20.0)
        _, _, sol = solve(inst)
        due = sol.deliveries.groupby(["product_id", "due_day"])["cases"].sum()
        lost = sol.shortages.set_index(["product_id", "day"])["shortage"]
        for (f, d), demand in [((A, 1), 20), ((B, 4), 7), ((A, 5), 3)]:
            self.assertAlmostEqual(due.get((f, d), 0.0) + lost[(f, d)], demand)
        self.assertEqual([], failed(inst, sol))

    def test_eventual_fill_rate_counts_late_delivery(self):
        # 10 due day 2 can't be on time. With a 95% target, the model is infeasible unless late counts.
        self.assertFalse(solve(tiny(4, {(A, 2): 10}, late=False, beta=0.95))[1].is_optimal)
        _, report, sol = solve(tiny(4, {(A, 2): 10}, beta=0.95))
        self.assertTrue(report.is_optimal)
        self.assertAlmostEqual(sol.shortages["shortage"].sum(), 0.0)

    def test_costs_reconcile_with_the_objective(self):
        _, report, sol = solve(tiny(6, {(A, 1): 20, (B, 4): 7}, capacity=10.0, penalty=20.0))
        self.assertAlmostEqual(sum(sol.costs.values()), report.objective, places=6)

    def test_no_negative_stock_or_backlog(self):
        _, _, sol = solve(tiny(6, {(A, 1): 20, (B, 3): 15}, capacity=10.0))
        self.assertGreaterEqual(sol.inventory["cases"].min(), -1e-9)
        self.assertGreaterEqual(sol.deliveries["cases"].min(), -1e-9)
        self.assertGreaterEqual(sol.shortages["shortage"].min(), -1e-9)


class FaultsAreCaught(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inst = tiny(5, {(A, 1): 20}, capacity=10.0)
        cls.sol = solve(cls.inst)[2]

    def edited(self, frame):
        return replace(self.sol, deliveries=frame)

    def test_good_plan_passes(self):
        self.assertEqual([], failed(self.inst, self.sol))

    def test_early_delivery_is_caught(self):
        d = self.sol.deliveries.copy()
        row = d.query("cases > 0").index[0]
        d.loc[row, "delivery_day"] = d.loc[row, "due_day"] - 1
        d.loc[row, "delay"] = -1
        self.assertIn("no unit is delivered before its due date", failed(self.inst, self.edited(d)))

    def test_delivery_beyond_grace_is_caught(self):
        d = self.sol.deliveries.copy()
        row = d.query("cases > 0").index[0]
        d.loc[row, "delay"] = 4
        d.loc[row, "delivery_day"] = d.loc[row, "due_day"] + 4
        self.assertIn("no unit is delivered beyond the grace period", failed(self.inst, self.edited(d)))

    def test_lost_and_delivered_at_once_is_caught(self):
        sh = self.sol.shortages.copy()
        sh.loc[(sh["product_id"] == A) & (sh["day"] == 1), "shortage"] = 5.0  # lost 5 while all 20 are delivered
        self.assertIn("every unit of demand is delivered once or lost, never both and never twice", failed(self.inst, replace(self.sol, shortages=sh)))

    def test_delivery_not_supported_by_stock_is_caught(self):
        d = self.sol.deliveries.copy()
        d.loc[d.query("cases > 0").index[0], "cases"] += 5.0
        self.assertIn("market stock changes by arrivals minus deliveries, every market and day", failed(self.inst, self.edited(d)))

    def test_misreported_late_cost_is_caught(self):
        sol = replace(self.sol, objective=self.sol.objective - 10.0)
        self.assertIn("objective matches a recalculation from the tables", failed(self.inst, sol))


class OtherLayers(unittest.TestCase):
    def test_late_delivery_in_4b_and_layer5_reconciles(self):
        inst = tiny(4, {(A, 2): 10, (B, 4): 5})
        setup = milp_examples.tiny_setup()
        m = milp_model.build(inst, setup, milp_model.CHANGEOVER)
        report = milp_solver.solve(m, gap=0.0)
        sol = milp_results.extract(m, inst, report, milp_model.CHANGEOVER)
        self.assertEqual([], [c.name for c in milp_validation.validate(inst, setup, sol) if not c.passed])
        res = int_examples.tiny_resources(inst)
        m5 = int_model.build_integrated(inst, setup, res, True, True)
        r5 = milp_solver.solve(m5, gap=0.0)
        s5 = int_results.extract(m5, inst, r5)
        self.assertEqual([], [c.name for c in int_validation.validate(inst, setup, res, s5) if not c.passed])
        self.assertGreater(s5.milp.base.costs["late delivery"], 0.0)  # the day-2 demand must be late

    def test_need_limit_widens_by_the_grace_period(self):
        inst = tiny(6, {(A, 2): 7, (A, 4): 10})
        # Without late delivery a day-1 batch (at the market on day 3) can't serve day-2 demand; with it, it can.
        self.assertEqual(bounds.need_limit(tiny(6, {(A, 2): 7, (A, 4): 10}, late=False), "P", A, 1), 10.0)
        self.assertEqual(bounds.need_limit(inst, "P", A, 1), 17.0)


class FullData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = generate.load_config(ROOT)
        cls.base = lp_data.load_instance(ROOT, cls.config)

    def test_switched_off_gives_the_existing_answer(self):
        self.assertAlmostEqual(lp_solver.solve(lp_model.build_model(self.base)).objective, 534614.3314, places=3)

    def test_feasible_and_valid_on_the_base_data(self):
        inst = lp_data.with_late_delivery(self.base, self.config)
        m = lp_model.build_model(inst)
        report = lp_solver.solve(m)
        self.assertTrue(report.is_optimal)
        sol = lp_results.extract(m, inst, report)
        self.assertEqual([], failed(inst, sol))
        self.assertAlmostEqual(sum(sol.costs.values()), report.objective, places=4)

    def test_parameters_come_from_config(self):
        inst = lp_data.with_late_delivery(self.base, self.config, penalty_multiplier=2.0, churn_multiplier=0.5, clv_margin_multiple=12)
        self.assertEqual(inst.late.penalty, (0.0, 4.0, 8.0, 14.0))
        self.assertEqual(inst.late.churn, (0.0, 0.01, 0.025, 0.06))
        mean_cost = sum(self.base.unit_cost[p, "F1"] for p in self.base.plants) / 2
        self.assertAlmostEqual(inst.late.clv["M1", "F1"], 12 * (self.base.shortage_penalty["M1", "F1"] - mean_cost))

    def test_late_delivery_needs_market_stock(self):
        inst = replace(self.base, options=replace(self.base.options, market_stock=False))
        with self.assertRaises(ValueError):
            lp_data.with_late_delivery(inst, self.config)


if __name__ == "__main__":
    unittest.main()
