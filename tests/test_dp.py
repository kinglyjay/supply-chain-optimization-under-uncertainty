"""Task 10 Part A: single-node dynamic program. Answers worked out by hand first."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from northstar.dp import milp, model as dp  # noqa: E402


def problem(demand, K=10.0, c=1.0, h=1.0, pi=20.0, i_max=10.0, q_max=10.0, i0=0.0):
    return dp.NodeProblem(K, c, h, pi, 1.0, i_max, q_max, i0, demand)


class HandExamples(unittest.TestCase):
    def test_two_days_one_order(self):
        """Demand 3 then 3, K 10, c 1, h 1. One order of 6 on day 1: 10 + 6 + 3 holding = 19 (two orders: 26)."""
        r = dp.solve(problem([[(3.0, 1.0)], [(3.0, 1.0)]]))
        self.assertAlmostEqual(r.expected_cost, 19.0)
        self.assertEqual(r.order_up_to[0, 0], 6.0)

    def test_newsvendor_day(self):
        """One day, demand 0 or 4 (1/2 each), no fixed cost, c 1, h 1, pi 5: order up to 4, expected cost 6.
        Critical ratio (pi - c) / (pi + h) = 2/3, so the 2/3 quantile of demand: 4."""
        r = dp.solve(problem([[(0.0, 0.5), (4.0, 0.5)]], K=0.0, pi=5.0))
        self.assertAlmostEqual(r.expected_cost, 6.0)
        self.assertEqual(r.order_up_to[0, 0], 4.0)

    def test_order_limit_binds(self):
        """Demand 8 on day 1, order limit 5: order 5, lose 3. 10 + 5 + 3 x 20 = 75."""
        r = dp.solve(problem([[(8.0, 1.0)]], q_max=5.0))
        self.assertAlmostEqual(r.expected_cost, 75.0)


class AgainstMILP(unittest.TestCase):
    def test_dp_equals_milp_deterministic(self):
        """Five days of known demand: the DP and the MILP find the same optimal cost (identical assumptions)."""
        d = [4.0, 0.0, 7.0, 3.0, 5.0]
        p = problem([[(x, 1.0)] for x in d], K=12.0, h=0.5, i0=2.0, q_max=9.0)
        r = dp.solve(p)
        rm, orders, _ = milp.solve(p, d)
        self.assertAlmostEqual(r.expected_cost, rm.objective, places=6)
        self.assertAlmostEqual(dp.evaluate_plan(p, orders), rm.objective, places=6)  # the MILP plan, evaluated by the DP's arithmetic


class Structure(unittest.TestCase):
    def test_s_S_detected(self):
        """Stationary demand 0-4 with a fixed cost: each day orders only below some s, up to one S."""
        p = problem([[(0.0, 0.2), (1.0, 0.2), (2.0, 0.2), (3.0, 0.2), (4.0, 0.2)]] * 4, K=6.0, pi=8.0)
        rows = dp.policy_structure(dp.solve(p), p)
        self.assertTrue(all(r["violations"] == 0 for r in rows))
        self.assertTrue(any(r["orders"] > 0 for r in rows))

    def test_fixed_plan_evaluation(self):
        """A fixed plan of 6 on day 1 with demand 3, 3 costs 19, as in the first example."""
        p = problem([[(3.0, 1.0)], [(3.0, 1.0)]])
        self.assertAlmostEqual(dp.evaluate_plan(p, [6.0, 0.0]), 19.0)


if __name__ == "__main__":
    unittest.main()
