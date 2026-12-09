"""Layer 4 tests. Answers here were worked out by hand or by exhaustive enumeration."""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pyomo.environ as pyo  # noqa: E402

from northstar.data import generate  # noqa: E402
from northstar.lp import data as lp_data, model as lp_model, solver as lp_solver  # noqa: E402
from northstar.milp import bounds, data as milp_data, examples, model, results, solver, validation  # noqa: E402
from northstar.milp.examples import A, B, tiny_instance, tiny_setup  # noqa: E402
from northstar.milp.validation import walk_day  # noqa: E402


def solved(inst, setup, mode, m_kind="tight"):
    m = model.build(inst, setup, mode, m_kind)
    report = solver.solve(m, gap=0.0)
    return m, report


def plan(inst, setup, mode):
    m, report = solved(inst, setup, mode)
    return results.extract(m, inst, report, mode)


def failed_names(inst, setup, sol):
    return [c.name for c in validation.validate(inst, setup, sol) if not c.passed]


def edit_production(sol, plant, family, day, cases):
    frame = sol.base.production.copy()
    frame.loc[(frame["node_id"] == plant) & (frame["product_id"] == family) & (frame["day"] == day), "cases"] = cases
    return replace(sol, base=replace(sol.base, production=frame))


class HandExamples(unittest.TestCase):
    def test_hand_examples(self):
        for ex in examples.all_examples():
            with self.subTest(ex.name):
                m, report = solved(ex.instance, ex.setup, ex.mode)
                self.assertTrue(report.is_optimal)
                self.assertAlmostEqual(report.objective, ex.expected_objective, places=6)
                sol = results.extract(m, ex.instance, report, ex.mode)
                self.assertEqual(sum(round(v) for v in (sol.setups or sol.moves).values()), ex.expected_changeovers)
                self.assertEqual([], failed_names(ex.instance, ex.setup, sol))

    def test_setup_tipping_point_is_where_the_hand_working_says(self):
        # One batch costs 130 + S and two cost 120 + 2S, so they tie at S = 10.
        demand = {(A, 3): 10, (A, 4): 10}
        below = solved(tiny_instance(4, demand), tiny_setup(setup_cost=9), model.SETUP)[1].objective
        above = solved(tiny_instance(4, demand), tiny_setup(setup_cost=11), model.SETUP)[1].objective
        self.assertAlmostEqual(below, 120 + 2 * 9)
        self.assertAlmostEqual(above, 130 + 11)

    def test_4a_ignores_the_initial_setup_and_4b_does_not(self):
        demand = {(A, 3): 10, (A, 4): 10}
        on_a = solved(tiny_instance(4, demand), tiny_setup(start=A, setup_cost=5), model.SETUP)[1].objective
        on_b = solved(tiny_instance(4, demand), tiny_setup(start=B, setup_cost=5), model.SETUP)[1].objective
        self.assertAlmostEqual(on_a, on_b)
        self.assertAlmostEqual(solved(tiny_instance(4, demand), tiny_setup(start=B), model.CHANGEOVER)[1].objective
                               - solved(tiny_instance(4, demand), tiny_setup(start=A), model.CHANGEOVER)[1].objective, 9.0)


class SetupLogic(unittest.TestCase):
    def test_physical_rule(self):
        self.assertEqual(walk_day(A, B, 0, 0), (A, {A}))
        self.assertEqual(walk_day(A, B, 1, 0), (B, {A, B}))
        self.assertEqual(walk_day(A, B, 1, 1), (A, {A, B}))
        self.assertIsNone(walk_day(A, B, 0, 1))

    def test_logic_table_matches_the_physical_rule(self):
        rows = examples.logic_table()
        self.assertEqual(len(rows), 32)  # 2 starts x 2 x 2 changeovers x 4 end states
        self.assertEqual([], [r for r in rows if r["Match"] != "Yes"])
        self.assertEqual(sum(r["Model"] == "allowed" for r in rows), 6)  # 3 legal days from each start

    def test_cannot_be_set_up_for_both_families(self):
        m = model.build(tiny_instance(3, {}), tiny_setup(), model.CHANGEOVER)
        m.line_state["P", A, 2].fix(1)
        m.line_state["P", B, 2].fix(1)
        self.assertFalse(solver.solve(m).has_solution)

    def test_cannot_be_set_up_for_no_family(self):
        m = model.build(tiny_instance(3, {}), tiny_setup(), model.CHANGEOVER)
        m.line_state["P", A, 2].fix(0)
        m.line_state["P", B, 2].fix(0)
        self.assertFalse(solver.solve(m).has_solution)

    def test_initial_setup_cannot_be_chosen(self):
        m = model.build(tiny_instance(3, {}), tiny_setup(start=A), model.CHANGEOVER)
        m.line_state["P", B, 1].fix(1)
        self.assertFalse(solver.solve(m).has_solution)

    def test_no_production_without_a_setup_in_4a(self):
        m = model.build(tiny_instance(4, {(A, 4): 10}), tiny_setup(), model.SETUP, "capacity")
        m.setup["P", A, 1].fix(0)
        m.make["P", A, 1].fix(1.0)
        self.assertFalse(solver.solve(m).has_solution)

    def test_no_production_of_the_other_family_without_a_changeover_in_4b(self):
        m = model.build(tiny_instance(4, {(B, 4): 10}), tiny_setup(start=A), model.CHANGEOVER, "capacity")
        m.changeover["P", A, B, 1].fix(0)
        m.make["P", B, 1].fix(1.0)
        self.assertFalse(solver.solve(m).has_solution)

    def test_more_than_two_families_is_refused(self):
        inst = tiny_instance(3, {})
        inst.families = [A, B, "C"]
        with self.assertRaises(ValueError):
            model.build(inst, tiny_setup(), model.CHANGEOVER)


class ChangeoverAccounting(unittest.TestCase):
    def test_changeover_time_uses_line_hours(self):
        # 20 hours; 10 of each family due on day 3. Time 1 costs one case; time 0 costs none.
        both = {(A, 3): 10, (B, 3): 10}
        self.assertAlmostEqual(solved(tiny_instance(3, both, capacity=20), tiny_setup(ab_hours=0), model.CHANGEOVER)[1].objective, 124.0)
        self.assertAlmostEqual(solved(tiny_instance(3, both, capacity=20), tiny_setup(ab_hours=1), model.CHANGEOVER)[1].objective, 218.0)

    def test_setup_time_uses_line_hours_in_the_4a_variant(self):
        # 20 hours and two setups of 1 hour leave 18 cases: 18 x 6 + 2 x 10 + 2 x 100 = 328.
        both = {(A, 3): 10, (B, 3): 10}
        self.assertAlmostEqual(solved(tiny_instance(3, both, capacity=20), tiny_setup(setup_hours=1), model.SETUP)[1].objective, 328.0)

    def test_setting_mean_setup_hours(self):
        hours = milp_data.with_mean_setup_hours(tiny_setup(ab_hours=1, ba_hours=2)).setup_hours
        self.assertEqual(hours["P", B], 1.0)  # time to change into B is A to B
        self.assertEqual(hours["P", A], 2.0)

    def test_round_trip_in_one_day_pays_both_directions(self):
        # A and B due on day 3, and more A on day 4 with B to A chosen free in hours. Force the round trip.
        m = model.build(tiny_instance(3, {(B, 3): 5}), tiny_setup(start=A), model.CHANGEOVER)
        m.changeover["P", A, B, 1].fix(1)
        m.changeover["P", B, A, 1].fix(1)
        report = solver.solve(m, gap=0.0)
        self.assertAlmostEqual(report.objective, 5 * 6 + 4 + 9)
        self.assertEqual(round(pyo.value(m.line_state["P", A, 2])), 1)


class Enumeration(unittest.TestCase):
    def test_4b_equals_the_best_of_all_schedules(self):
        for name, inst, setup in examples.random_instances(count=3):
            with self.subTest(name):
                best, _ = examples.enumerate_changeover(inst, setup)
                self.assertAlmostEqual(solved(inst, setup, model.CHANGEOVER)[1].objective, best, places=6)

    def test_4a_equals_the_best_of_all_setup_choices(self):
        inst = tiny_instance(3, {(A, 3): 15, (B, 3): 8}, capacity=20)
        setup = tiny_setup(setup_cost=25.0)
        best, count = examples.enumerate_setup(inst, setup)
        self.assertEqual(count, 64)
        self.assertAlmostEqual(solved(inst, setup, model.SETUP)[1].objective, best, places=6)


class Bounds(unittest.TestCase):
    def test_capacity_limit(self):
        inst = tiny_instance(3, {}, capacity=20, overtime=True, overtime_cap=4)
        self.assertEqual(bounds.capacity_limit(inst, "P", A), 24.0)
        self.assertEqual(bounds.capacity_limit(inst, "P", A, hours_lost=2.0), 22.0)
        self.assertEqual(bounds.capacity_limit(inst, "P", A, hours_lost=99.0), 0.0)

    def test_earliest_arrival(self):
        self.assertEqual(bounds.earliest_arrival(tiny_instance(3, {}), "P"), {"P": 0, "D": 1, "M": 2})

    def test_need_limit_counts_only_demand_the_batch_can_reach(self):
        inst = tiny_instance(5, {(A, 2): 7, (A, 3): 10, (A, 4): 20})
        self.assertEqual(bounds.need_limit(inst, "P", A, 1), 30.0)  # day 2 can't be reached from day 1
        self.assertEqual(bounds.need_limit(inst, "P", A, 2), 20.0)
        self.assertEqual(bounds.need_limit(inst, "P", A, 3), 0.0)

    def test_need_limit_includes_reachable_ending_stock(self):
        inst = tiny_instance(3, {}, plants=("P",))
        inst = replace(inst, ending_stock={("D", A): 4.0}, options=replace(inst.options, ending_stock=True))
        self.assertEqual(bounds.need_limit(inst, "P", A, 2), 4.0)  # arrives day 3
        self.assertEqual(bounds.need_limit(inst, "P", A, 3), 0.0)  # would arrive day 4

    def test_every_choice_of_m_gives_the_same_optimum(self):
        for name, inst, setup in examples.random_instances():
            for mode in (model.SETUP, model.CHANGEOVER):
                with self.subTest(f"{name} {mode}"):
                    values = [solved(inst, setup, mode, kind)[1].objective for kind in ("tight", "capacity", "loose")]
                    self.assertAlmostEqual(values[0], values[1], places=6)
                    self.assertAlmostEqual(values[0], values[2], places=6)

    def test_tighter_m_never_weakens_the_relaxation(self):
        inst = tiny_instance(5, {(A, 4): 12, (B, 5): 9}, capacity=30)
        for mode in (model.SETUP, model.CHANGEOVER):
            with self.subTest(mode):
                tight, cap, loose = (solver.relaxation_bound(model.build(inst, tiny_setup(), mode, kind)) for kind in ("tight", "capacity", "loose"))
                self.assertGreaterEqual(tight, cap - 1e-9)
                self.assertGreaterEqual(cap, loose - 1e-9)
                self.assertGreater(tight, loose)


class FaultsAreCaught(unittest.TestCase):
    """Each check must fail on a plan broken in the way it exists to catch."""

    @classmethod
    def setUpClass(cls):
        cls.inst = tiny_instance(3, {(A, 3): 10, (B, 3): 10})
        cls.setup = tiny_setup()
        cls.sol = plan(cls.inst, cls.setup, model.CHANGEOVER)

    def test_good_plan_passes(self):
        self.assertEqual([], failed_names(self.inst, self.setup, self.sol))

    def test_making_a_family_without_a_setup(self):
        inst = tiny_instance(3, {(A, 3): 10})
        sol = edit_production(plan(inst, tiny_setup(), model.CHANGEOVER), "P", B, 2, 1.0)
        self.assertIn("nothing is made without an active setup", failed_names(inst, tiny_setup(), sol))

    def test_making_a_family_without_a_setup_in_4a(self):
        inst = tiny_instance(3, {(A, 3): 10})
        sol = edit_production(plan(inst, tiny_setup(), model.SETUP), "P", B, 2, 1.0)
        self.assertIn("nothing is made without an active setup", failed_names(inst, tiny_setup(), sol))

    def test_two_states_at_once(self):
        sol = replace(self.sol, state={**self.sol.state, ("P", B, 1): 1.0})
        self.assertIn("exactly one family is set up at the start of every day", failed_names(self.inst, self.setup, sol))

    def test_wrong_initial_setup(self):
        sol = replace(self.sol, state={**self.sol.state, ("P", A, 1): 0.0, ("P", B, 1): 1.0})
        self.assertIn("each day starts where the walk from the initial setup says it must", failed_names(self.inst, self.setup, sol))

    def test_leaving_a_family_the_line_is_not_on(self):
        inst = tiny_instance(3, {(A, 3): 10})
        good = plan(inst, tiny_setup(), model.CHANGEOVER)
        sol = replace(good, moves={**good.moves, ("P", B, A, 2): 1.0})
        self.assertIn("no changeover leaves a family the line isn't on", failed_names(inst, tiny_setup(), sol))

    def test_changeover_time_left_out_of_capacity(self):
        inst = tiny_instance(3, {(A, 3): 10, (B, 3): 10}, capacity=20)
        setup = tiny_setup()
        good = plan(inst, setup, model.CHANGEOVER)  # uses 19 cases and 1 changeover hour
        sol = edit_production(good, "P", B, 1, float(good.base.production.query("product_id == 'B' and day == 1")["cases"].iloc[0]) + 1.0)
        self.assertIn("production and changeover hours fit within line hours plus overtime", failed_names(inst, setup, sol))

    def test_unpaid_changeover(self):
        sol = replace(self.sol, block_cost=0.0)
        self.assertIn("setup or changeover cost matches a recalculation from the walk", failed_names(self.inst, self.setup, sol))

    def test_fractional_binary(self):
        sol = replace(self.sol, moves={**self.sol.moves, ("P", A, B, 1): 0.6})
        self.assertIn("setup and changeover decisions are whole numbers", failed_names(self.inst, self.setup, sol))

    def test_paying_for_an_unused_setup(self):
        inst = tiny_instance(3, {(A, 3): 10})
        good = plan(inst, tiny_setup(), model.SETUP)
        sol = replace(good, setups={**good.setups, ("P", B, 2): 1.0})
        self.assertIn("no setup is paid for on a day the family isn't made", failed_names(inst, tiny_setup(), sol))

    def test_oversized_batch(self):
        inst = tiny_instance(3, {(A, 3): 10})
        sol = edit_production(plan(inst, tiny_setup(), model.CHANGEOVER), "P", A, 1, 50.0)
        self.assertIn("no batch exceeds what could still be useful", failed_names(inst, tiny_setup(), sol))

    def test_time_limited_plan_is_not_called_optimal(self):
        base = replace(self.sol.base, status="maxTimeLimit")
        sol = replace(self.sol, base=base)
        self.assertIn("solver proved optimality", failed_names(self.inst, self.setup, sol))


class Measures(unittest.TestCase):
    def test_comparison_measures_by_hand(self):
        # H5: 10 of A and 10 of B on day 1, on 100 hours a day, with a 1-hour changeover from A to B.
        inst = tiny_instance(3, {(A, 3): 10, (B, 3): 10})
        setup = tiny_setup()
        row = results.metrics(inst, setup, plan(inst, setup, model.CHANGEOVER))
        self.assertEqual(row["changeovers"], 1)
        self.assertEqual(row["round_trip_days"], 0)
        self.assertEqual(row["production_family_days"], 2)
        self.assertEqual(row["days_making_both_families"], 1)
        self.assertAlmostEqual(row["changeover_hours"], 1.0)
        self.assertAlmostEqual(row["line_utilization"], 21 / 300)
        self.assertAlmostEqual(row["cost_setup_or_changeover"], 4.0)

    def test_round_trip_is_counted(self):
        inst = tiny_instance(3, {(B, 3): 5})
        setup = tiny_setup()
        m = model.build(inst, setup, model.CHANGEOVER)
        m.changeover["P", A, B, 1].fix(1)
        m.changeover["P", B, A, 1].fix(1)
        sol = results.extract(m, inst, solver.solve(m, gap=0.0), model.CHANGEOVER)
        self.assertEqual(results.metrics(inst, setup, sol)["round_trip_days"], 1)


class FullInstance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = generate.load_config(ROOT)
        cls.inst = lp_data.load_instance(ROOT, cls.config)
        cls.setup = milp_data.load_setup_data(ROOT, cls.config)

    def test_initial_setups_are_loaded(self):
        self.assertEqual(self.setup.initial_setup, {"P1": "F1", "P2": "F2"})

    def test_changeover_data_is_sequence_dependent(self):
        self.assertEqual(self.setup.changeover_hours["P1", "F1", "F2"], 1.5)
        self.assertEqual(self.setup.changeover_hours["P1", "F2", "F1"], 3.0)
        self.assertEqual(self.setup.changeover_cost["P1", "F2", "F1"], 418.16)
        self.assertEqual(self.setup.changeover_cost["P2", "F1", "F2"], 312.51)

    def test_every_lp_constraint_is_preserved(self):
        lp = lp_model.build_model(self.inst)
        names = [c.name for c in lp.component_objects(pyo.Constraint)]
        self.assertEqual(len(names), 10)
        for mode in (model.SETUP, model.CHANGEOVER):
            m = model.build(self.inst, self.setup, mode)
            for name in names:
                with self.subTest(f"{mode} {name}"):
                    self.assertEqual(len(getattr(m, name)), len(getattr(lp, name)))

    def test_lp_rows_other_than_capacity_are_identical(self):
        lp = lp_model.build_model(self.inst)
        m = model.build(self.inst, self.setup, model.CHANGEOVER)
        for name in ("plant_balance", "dc_balance", "market_balance", "storage_limit", "dock_limit", "ending_stock", "fill_rate"):
            for key in getattr(lp, name):
                self.assertEqual(str(getattr(lp, name)[key].expr), str(getattr(m, name)[key].expr))

    def test_lp_objective_is_unchanged(self):
        self.assertAlmostEqual(lp_solver.solve(lp_model.build_model(self.inst)).objective, 534614.3314, places=3)

    def test_binary_counts_match_the_formulation(self):
        count = lambda m: sum(1 for v in m.component_data_objects(pyo.Var) if v.is_binary())
        self.assertEqual(count(model.build(self.inst, self.setup, model.SETUP)), 2 * 2 * 21)
        self.assertEqual(count(model.build(self.inst, self.setup, model.CHANGEOVER)), 2 * 2 * 22 + 2 * 2 * 21)

    def test_tight_bounds_never_exceed_capacity(self):
        for p in self.inst.plants:
            for f in self.inst.families:
                for t in self.inst.periods:
                    self.assertLessEqual(bounds.upper_bound(self.inst, p, f, t), bounds.capacity_limit(self.inst, p, f) + 1e-9)

    def test_nothing_made_on_the_last_day_is_useful(self):
        # Nothing ships on day 21, and plants have no ending-stock target.
        for p in self.inst.plants:
            for f in self.inst.families:
                self.assertEqual(bounds.upper_bound(self.inst, p, f, 21), 0.0)


if __name__ == "__main__":
    unittest.main()
