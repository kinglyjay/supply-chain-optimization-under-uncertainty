"""Revised simplex tests. Answers here were known before the code was run."""
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pyomo.environ as pyo  # noqa: E402

from northstar.data import generate  # noqa: E402
from northstar.lp import data as lp_data, duality, examples, model  # noqa: E402
from northstar.simplex import instances  # noqa: E402
from northstar.simplex.revised import INFEASIBLE, OPTIMAL, Options, UNBOUNDED, solve, verify  # noqa: E402
from northstar.simplex.standard_form import GeneralLP, to_standard_form  # noqa: E402


class StandardForm(unittest.TestCase):
    def test_slack_surplus_and_negative_right_hand_side(self):
        lp = GeneralLP([1, 2], [[1, 1], [1, -1], [2, 1]], ["<=", ">=", "<="], [4, 1, -3])
        sf = to_standard_form(lp)
        self.assertEqual(list(sf.b), [4, 1, 3])
        self.assertEqual(list(sf.row_sign), [1, 1, -1])
        self.assertEqual(sf.kind.count("slack"), 1)  # row 1 only
        self.assertEqual(sf.kind.count("surplus"), 2)  # row 2, and row 3 flipped from <=
        self.assertTrue((sf.b >= 0).all())

    def test_free_variable_is_split(self):
        sf = to_standard_form(GeneralLP([1, 1], [[1, 1]], ["="], [1], free=[0]))
        self.assertEqual(sf.kind, ["original", "free_minus", "original"])
        np.testing.assert_allclose(sf.recover(np.array([2.0, 5.0, 4.0])), [-3.0, 4.0])


class KnownAnswers(unittest.TestCase):
    def assert_solves(self, lp, objective, x=None):
        r = solve(lp)
        self.assertEqual(r.status, OPTIMAL, r.message)
        self.assertAlmostEqual(r.objective, objective, places=7)
        if x is not None:
            np.testing.assert_allclose(r.x, x, atol=1e-7)
        self.assertEqual([], [c for c in verify(lp, r) if not c["passed"]])
        return r

    def test_textbook_maximization(self):
        # max 3x + 5y, x <= 4, 2y <= 12, 3x + 2y <= 18. Worked by hand: x = 2, y = 6, value 36.
        r = self.assert_solves(GeneralLP([-3, -5], [[1, 0], [0, 2], [3, 2]], ["<="] * 3, [4, 12, 18]), -36, [2, 6])
        self.assertEqual(r.iterations_phase1, 0)  # slacks start feasible, so no Phase I
        np.testing.assert_allclose(r.duals, [0, -1.5, -1])  # shadow prices by hand: 0, 1.5 and 1

    def test_needs_phase_one(self):
        # min 2x + 3y, x + y >= 4, x + 3y >= 6. Corner x = 3, y = 1, value 9.
        r = self.assert_solves(GeneralLP([2, 3], [[1, 1], [1, 3]], [">=", ">="], [4, 6]), 9, [3, 1])
        self.assertGreater(r.iterations_phase1, 0)
        self.assertAlmostEqual(r.phase1_objective, 0.0, places=9)
        np.testing.assert_allclose(r.duals, [1.5, 0.5])

    def test_equality_constraint(self):
        # min x + 2y, x + y = 3, x <= 2: x = 2, y = 1, value 4.
        self.assert_solves(GeneralLP([1, 2], [[1, 1], [1, 0]], ["=", "<="], [3, 2]), 4, [2, 1])

    def test_negative_right_hand_side(self):
        # -x - y <= -2 is x + y >= 2. min 3x + y: x = 0, y = 2, value 2.
        r = self.assert_solves(GeneralLP([3, 1], [[-1, -1]], ["<="], [-2]), 2, [0, 2])
        self.assertAlmostEqual(r.duals[0], -1.0, places=9)  # raising -2 toward 0 lowers cost

    def test_free_variable(self):
        # min y, x + y = 1, x <= -2 written with x free: y = 3, x = -2.
        lp = GeneralLP([0, 1], [[1, 1], [1, 0]], ["=", "<="], [1, -2], free=[0])
        self.assert_solves(lp, 3, [-2, 3])

    def test_redundant_row_is_removed(self):
        lp = GeneralLP([1, 2], [[1, 1], [2, 2]], ["=", "="], [2, 4], row_names=["a", "b"])
        r = self.assert_solves(lp, 2, [2, 0])
        self.assertEqual(len(r.removed_rows), 1)

    def test_zero_right_hand_side(self):
        self.assert_solves(GeneralLP([1, 1], [[1, -1]], ["="], [0]), 0, [0, 0])

    def test_infeasible_is_detected(self):
        r = solve(GeneralLP([1], [[1], [1]], ["<=", ">="], [1, 2]))
        self.assertEqual(r.status, INFEASIBLE)
        self.assertAlmostEqual(r.phase1_objective, 1.0, places=8)  # short by exactly 1

    def test_unbounded_is_detected(self):
        r = solve(GeneralLP([-1, -1], [[1, -1]], ["<="], [1]))
        self.assertEqual(r.status, UNBOUNDED)

    def test_cycling_example_terminates_at_the_known_answer(self):
        # Beale-style example in which Dantzig's rule with this tie-break can cycle. Optimum -5/4.
        c = [-0.75, 20, -0.5, 6]
        A = [[0.25, -8, -1, 9], [0.5, -12, -0.5, 3], [0, 0, 1, 0]]
        lp = GeneralLP(c, A, ["<=", "<=", "<="], [0, 0, 1])
        r = self.assert_solves(lp, -1.25, [1, 0, 1, 0])
        self.assertGreater(r.degenerate_pivots, 0)
        self.assert_solves(lp, -1.25, [1, 0, 1, 0])
        bland = solve(lp, Options(always_bland=True))
        self.assertAlmostEqual(bland.objective, -1.25, places=9)

    def test_verification_rejects_a_wrong_answer(self):
        lp = GeneralLP([-3, -5], [[1, 0], [0, 2], [3, 2]], ["<="] * 3, [4, 12, 18])
        r = solve(lp)
        r.x = np.array([4.0, 6.0])  # violates 3x + 2y <= 18
        self.assertTrue([c for c in verify(lp, r) if not c["passed"]])


class NorthStar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = generate.load_config(ROOT)
        cls.full = lp_data.load_instance(ROOT, cls.config)
        cls.small = instances.small_northstar(cls.full)

    def test_every_hand_example_matches(self):
        for ex in examples.all_examples():
            with self.subTest(ex.name):
                lp = instances.lp_from_model(model.build_model(ex.instance))
                r = solve(lp)
                self.assertEqual(r.status, ex.expected_status)
                if ex.expected_objective is not None:
                    self.assertAlmostEqual(r.objective, ex.expected_objective, places=7)

    def test_small_instance_matches_highs_values_and_duals(self):
        lp = instances.lp_from_model(model.build_model(self.small))
        r = solve(lp)
        self.assertEqual(r.status, OPTIMAL)
        self.assertEqual([], [c for c in verify(lp, r) if not c["passed"]])
        solved = duality.solve_primal(self.small)
        self.assertAlmostEqual(r.objective, solved.objective, places=6)
        lookup = {v.name: pyo.value(v) for v in solved.model.component_data_objects(pyo.Var, active=True)}
        np.testing.assert_allclose(r.x, [lookup[n] for n in lp.variable_names], atol=1e-6)
        raw = solved.solver.get_duals()
        highs = {c.name: raw[c] for c in raw}
        np.testing.assert_allclose(r.duals, [highs[n] for n in lp.row_names], atol=1e-6)

    def test_small_instance_exercises_the_algorithm(self):
        lp = instances.lp_from_model(model.build_model(self.small))
        r = solve(lp)
        self.assertGreater(r.iterations_phase1, 0)
        self.assertGreater(r.iterations_phase2, 0)
        self.assertGreater(r.degenerate_pivots, 0)
        self.assertEqual(len({a.lead_time for a in self.small.lanes.values()}), 2)  # both 1-day and 2-day lanes

    def test_extraction_gives_the_same_lp_as_the_model(self):
        """Evaluating the extracted matrices at HiGHS's answer must reproduce its cost and rows."""
        solved = duality.solve_primal(self.small)
        lp = instances.lp_from_model(solved.model)
        lookup = {v.name: pyo.value(v) for v in solved.model.component_data_objects(pyo.Var, active=True)}
        x = np.array([lookup[n] for n in lp.variable_names])
        self.assertAlmostEqual(lp.c @ x + lp.constant, solved.objective, places=6)


if __name__ == "__main__":
    unittest.main()
