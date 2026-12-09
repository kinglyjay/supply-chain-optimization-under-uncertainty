"""Layer 5 tests. Answers here were worked out by hand first."""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pyomo.environ as pyo  # noqa: E402

from northstar.data import generate  # noqa: E402
from northstar.integrated import data as int_data, examples, model, results, validation  # noqa: E402
from northstar.lp import data as lp_data  # noqa: E402
from northstar.milp import data as milp_data, examples as milp_examples, model as milp_model, solver  # noqa: E402
from northstar.milp.examples import A, tiny_setup  # noqa: E402


def tiny(horizon, demand, **kw):
    base = milp_examples.tiny_instance(horizon, demand, capacity=100.0, overtime_cost=5.0, overtime_cap=4.0, **kw)
    return replace(base, options=replace(base.options, trip_cost_share=False))


def solve(inst, res, workforce=True, trucks=True, fix=None):
    m = model.build_integrated(inst, tiny_setup(), res, workforce, trucks)
    for (name, key), value in (fix or {}).items():
        getattr(m, name)[key].fix(value)
    return m, solver.solve(m, gap=0.0)


def failed(inst, res, sol, workforce=True, trucks=True):
    return [c.name for c in validation.validate(inst, tiny_setup(), res, sol, workforce, trucks) if not c.passed]


class HandExamples(unittest.TestCase):
    def test_hand_examples(self):
        for ex in examples.all_examples():
            with self.subTest(ex.name):
                m, report = solve(ex.instance, ex.resources, ex.workforce, ex.trucks)
                self.assertTrue(report.is_optimal)
                self.assertAlmostEqual(report.objective, ex.expected_objective, places=6)
                sol = results.extract(m, ex.instance, report, ex.workforce, ex.trucks)
                self.assertEqual([], failed(ex.instance, ex.resources, sol, ex.workforce, ex.trucks))


class WorkforceRules(unittest.TestCase):
    def test_a_worker_cannot_cover_another_shift(self):
        # 12 line hours on day 1. Three workers all on shift 1 would give 24 worker-hours, but shift 2's
        # 4 hours still need their own crew. With no workers on shift 2, only 8 cases can be made:
        # 8 x 6 + 2 workers x 8 hours + 4 lost x 100 = 464. Pooling worker-hours across shifts would give 96.
        inst = tiny(3, {(A, 3): 12})
        res = examples.tiny_resources(inst, shifts=(1, 2))
        _, report = solve(inst, res, trucks=False, fix={("workers", ("P", 2, 1)): 0})
        self.assertAlmostEqual(report.objective, 464.0)

    def test_overtime_needs_an_open_shift(self):
        inst = tiny(3, {}, overtime=True)
        res = examples.tiny_resources(inst)
        _, report = solve(inst, res, trucks=False, fix={("shift_open", ("P", 1, 1)): 0, ("overtime", ("P", 1)): 1.0})
        self.assertFalse(report.has_solution)

    def test_unavailable_shift_cannot_open(self):
        inst = tiny(3, {(A, 3): 3})
        res = examples.tiny_resources(inst)
        res = replace(res, available={**res.available, ("P", 1, 1): 0})
        _, report = solve(inst, res, trucks=False)
        # Only day 1 production reaches day 3, so with day 1's only shift closed the 3 cases are lost.
        self.assertAlmostEqual(report.objective, 3 * 100.0)

    def test_workers_capped_per_shift(self):
        # 8 line hours need a crew of 2 for the whole shift; a cap of 1 worker allows only 4 hours.
        inst = tiny(3, {(A, 3): 8})
        res = examples.tiny_resources(inst, max_workers=1)
        _, report = solve(inst, res, trucks=False)
        self.assertAlmostEqual(report.objective, 4 * 6 + 8 + 4 * 100.0)

    def test_shift_order_is_skipped_when_shifts_differ(self):
        inst = tiny(3, {})
        res = examples.tiny_resources(inst, shifts=(1, 2))
        res = replace(res, max_workers={("P", 1): 2, ("P", 2): 3})  # shift 2 is better, so no ordering
        m = model.build_integrated(inst, tiny_setup(), res, True, False)
        self.assertEqual(len(m.shift_order), 0)


class ShiftTieBreak(unittest.TestCase):
    def test_tie_break_prefers_one_full_shift(self):
        # 6 line hours on day 1 (the only day that reaches day 3): one shift with 2 workers, or two shifts
        # with 1 worker each, cost the same labor (2 x 8 = 16). The tie-break must open just one shift.
        inst = tiny(3, {(A, 3): 6})
        res = examples.tiny_resources(inst, shifts=(1, 2))
        m = model.build_integrated(inst, tiny_setup(), res, True, False, shift_tiebreak=0.01)
        report = solver.solve(m, gap=0.0)
        self.assertEqual(sum(round(pyo.value(v)) for v in m.shift_open.values()), 1)
        self.assertAlmostEqual(report.objective, 6 * 6 + 16 + 0.01 * 1, places=6)


class TruckRules(unittest.TestCase):
    def test_load_cannot_exceed_trips(self):
        inst = tiny(3, {(A, 3): 15})
        res = examples.tiny_resources(inst)
        _, report = solve(inst, res, workforce=False, fix={("trips", ("P-D", 1)): 1})
        # One P-D truck carries 10, so 5 cases are lost: 10 served at 6 + trips 5 + 7 + 5 x 100.
        self.assertAlmostEqual(report.objective, 60 + 12 + 500)

    def test_trucks_are_out_for_two_lead_times(self):
        inst = tiny(3, {})
        res = examples.tiny_resources(inst)
        m = model.build_integrated(inst, tiny_setup(), res, False, True)
        body = str(m.fleet_limit[2].body)
        self.assertIn("trips[P-D,1]", body)  # sent on day 1, back at the end of day 2
        self.assertIn("trips[P-D,2]", body)

    def test_per_case_trip_share_is_refused(self):
        inst = milp_examples.tiny_instance(3, {})
        inst = replace(inst, options=replace(inst.options, trip_cost_share=True))
        with self.assertRaises(ValueError):
            model.build_integrated(inst, tiny_setup(), examples.tiny_resources(inst), False, True)


class BlocksOff(unittest.TestCase):
    def test_both_blocks_off_gives_back_4b(self):
        for name, inst, setup in milp_examples.random_instances(count=4):
            with self.subTest(name):
                res = examples.tiny_resources(inst)
                four_b = solver.solve(milp_model.build(inst, setup, milp_model.CHANGEOVER), gap=0.0).objective
                layer5 = solver.solve(model.build_integrated(inst, setup, res, False, False), gap=0.0).objective
                self.assertAlmostEqual(four_b, layer5, places=6)

    def test_free_unlimited_labor_gives_back_4b(self):
        # Three 40-hour shifts, wage 0, plenty of workers: the workforce block can't bind, so the cost is
        # 4b's. (Three 8-hour shifts would cap the line at 24 hours a day, below its 100 machine hours.)
        inst = tiny(4, {(A, 3): 30, (A, 4): 20})
        res = examples.tiny_resources(inst, shifts=(1, 2, 3), hours=40.0, wage=0.0, max_workers=50, crew=1.0)
        four_b = solver.solve(milp_model.build(inst, tiny_setup(), milp_model.CHANGEOVER), gap=0.0).objective
        layer5 = solver.solve(model.build_integrated(inst, tiny_setup(), res, True, False), gap=0.0).objective
        self.assertAlmostEqual(four_b, layer5, places=6)


class FaultsAreCaught(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inst = tiny(3, {(A, 3): 15})
        cls.res = examples.tiny_resources(cls.inst)
        m, report = solve(cls.inst, cls.res)
        cls.sol = results.extract(m, cls.inst, report)

    def edited(self, **changes):
        return replace(self.sol, **changes)

    def test_good_plan_passes(self):
        self.assertEqual([], failed(self.inst, self.res, self.sol))

    def test_workers_on_a_closed_shift(self):
        sol = self.edited(shifts={**self.sol.shifts, ("P", 1, 2): 0.0}, workers={**self.sol.workers, ("P", 1, 2): 2.0})
        self.assertIn("workers only on open shifts, within each shift's limit", failed(self.inst, self.res, sol))

    def test_missing_crew(self):
        sol = self.edited(workers={**self.sol.workers, ("P", 1, 1): 0.0})
        self.assertIn("a full crew is present whenever the line runs, shift by shift", failed(self.inst, self.res, sol))

    def test_load_beyond_trucks(self):
        sol = self.edited(trips={**self.sol.trips, ("P-D", 1): 0.0})  # the plan ships 8 cases on P-D day 1
        self.assertIn("every lane-day's load fits in the trucks sent", failed(self.inst, self.res, sol))

    def test_fleet_exceeded(self):
        res = replace(self.res, fleet_size=1)
        self.assertIn("trucks on the road each day fit in the fleet plus premium trucks", failed(self.inst, res, self.sol))

    def test_fractional_trip(self):
        sol = self.edited(trips={**self.sol.trips, ("P-D", 1): 1.5})
        self.assertIn("trips and premium trucks are whole numbers", failed(self.inst, self.res, sol))

    def test_unreported_labor_cost(self):
        sol = self.edited(costs={**self.sol.costs, "labor": 0.0})
        self.assertIn("regular labor cost matches a recalculation", failed(self.inst, self.res, sol))


class FullData(unittest.TestCase):
    def test_resources_load(self):
        config = generate.load_config(ROOT)
        inst = lp_data.load_instance(ROOT, config)
        res = int_data.load_resources(ROOT, config, inst)
        self.assertEqual(res.shifts, [1, 2, 3])
        self.assertEqual((res.crew["P1"], res.max_workers["P1", 3], res.fleet_size, res.max_extra), (12.0, 14, 18, 3))
        self.assertTrue(all(v == 1 for v in res.available.values()))
        self.assertEqual(res.trip_cost["P1-D1"], 1665.52)


if __name__ == "__main__":
    unittest.main()
