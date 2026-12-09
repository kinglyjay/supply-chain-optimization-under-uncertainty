"""Tests of the fill-rate diagnostic's experiments and conclusions."""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "experiments"))

import fill_rate_diagnostic as diagnostic  # noqa: E402
from northstar.data import generate  # noqa: E402
from northstar.lp import data as lp_data, sensitivity  # noqa: E402

CONFIG = generate.load_config(ROOT)


class FillRateDiagnostic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inst = lp_data.load_instance(ROOT, CONFIG)
        cls.base = diagnostic.solve(cls.inst)

    def test_removing_the_fill_constraint_changes_nothing_in_the_base_case(self):
        run = diagnostic.solve(replace(self.inst, fill_rate={k: 0.0 for k in self.inst.markets}), remove_fill=True)
        self.assertAlmostEqual(run["objective"], self.base["objective"], places=6)
        self.assertAlmostEqual(diagnostic.lost_of(run), 0.0, places=6)

    def test_the_constraint_binds_exactly_when_the_penalty_is_low(self):
        test = sensitivity.scaled(self.inst, "shortage", 0.1)
        table = diagnostic.fill_table(test, diagnostic.solve(test)["solution"])
        for value in table["Achieved fill"]:
            self.assertAlmostEqual(value, 0.95, places=8)

    def test_duals_predict_the_penalty_where_sales_start_to_be_lost(self):
        lp = diagnostic.duality.solve_primal(self.inst)
        margins = diagnostic.margin_table(self.inst, diagnostic.duality.extract_duals(lp, self.inst))
        predicted = margins["Penalty could fall to (multiple)"].max()
        above = diagnostic.solve(sensitivity.scaled(self.inst, "shortage", predicted + 0.002))
        below = diagnostic.solve(sensitivity.scaled(self.inst, "shortage", predicted - 0.002))
        self.assertAlmostEqual(diagnostic.lost_of(above), 0.0, places=6)
        self.assertGreater(diagnostic.lost_of(below), 0.0)

    def test_cost_share_keeps_the_plant_gap_and_changes_only_unit_costs(self):
        test = diagnostic.cost_share(self.inst, 0.8)
        for f in self.inst.families:
            original = self.inst.unit_cost["P2", f] / self.inst.unit_cost["P1", f]
            self.assertAlmostEqual(test.unit_cost["P2", f] / test.unit_cost["P1", f], original, places=9)
        self.assertEqual(test.shortage_penalty, self.inst.shortage_penalty)
        self.assertEqual(test.line_hours, self.inst.line_hours)

    def test_experiments_do_not_change_the_instance(self):
        before = dict(self.inst.fill_rate), dict(self.inst.unit_cost), dict(self.inst.initial_inventory)
        diagnostic.cost_share(self.inst, 0.9)
        diagnostic.no_market_opening(self.inst, 0.94)
        diagnostic.no_overtime(self.inst)
        self.assertEqual(before, (dict(self.inst.fill_rate), dict(self.inst.unit_cost), dict(self.inst.initial_inventory)))


if __name__ == "__main__":
    unittest.main()
