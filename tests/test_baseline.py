"""Siloed baseline tests. Answers here were worked out by hand first."""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from northstar.baseline import costing, examples, policy  # noqa: E402
from northstar.lp.data import Lane, LPInstance, LPOptions  # noqa: E402
from northstar.milp import validation  # noqa: E402
from northstar.milp.examples import tiny_setup  # noqa: E402


def two_family_instance(capacity=100.0, overtime=False, demand_b=10.0, horizon=4, dock=1000.0):
    """P-D-M, both families in demand, nothing in stock. Lets the factory rule be checked by hand."""
    families = ["A", "B"]
    return LPInstance(
        periods=list(range(1, horizon + 1)), plants=["P"], dcs=["D"], markets=["M"], families=families,
        lanes={"P-D": Lane("P", "D", 1, 1.0), "D-M": Lane("D", "M", 1, 2.0)},
        hours_per_case={("P", f): 1.0 for f in families}, unit_cost={("P", f): 3.0 for f in families}, line_hours={"P": capacity},
        holding_cost={(n, f): 1.0 for n in "PDM" for f in families},
        initial_inventory={(n, f): 0.0 for n in "PDM" for f in families},
        storage={"P": 1000.0, "D": 1000.0, "M": 1000.0},
        demand={("M", f, t): (10.0 if f == "A" else demand_b) for f in families for t in range(1, horizon + 1)},
        shortage_penalty={("M", f): 100.0 for f in families}, fill_rate={"M": 0.0},
        dock={"D": dock, "M": dock}, overtime_cap={"P": 10.0}, overtime_cost={"P": 5.0},
        options=LPOptions(market_stock=True, overtime=overtime, dock=True),
    )


class HandTrace(unittest.TestCase):
    def test_hand_trace(self):
        table, ok = examples.check_hand_trace()
        self.assertTrue(ok, table.to_string())
        self.assertEqual(len(table), 5)

    def test_trace_plan_passes_every_physical_check(self):
        inst = examples.trace_instance()
        sim = policy.simulate(inst, tiny_setup(start="A"), policy.PolicySettings())
        sol = costing.as_solution(inst, tiny_setup(start="A"), sim)
        self.assertEqual([], [c.name for c in validation.validate(inst, tiny_setup(start="A"), sol, require_proof=False) if not c.passed])

    def test_trace_cost_by_hand(self):
        # Made 105 at 3. Moved 85 on P-D at 1 (day 5's 20 can't ship) and 65 on D-M at 2. Stock-days: M 95, D 140, P 20.
        inst = examples.trace_instance()
        sol = costing.as_solution(inst, tiny_setup(start="A"), policy.simulate(inst, tiny_setup(start="A"), policy.PolicySettings()))
        self.assertAlmostEqual(sol.base.costs["production"], 315.0)
        self.assertAlmostEqual(sol.base.costs["transport"], 85 * 1 + 65 * 2)
        self.assertAlmostEqual(sol.base.costs["holding"], 95 + 140 + 20)
        self.assertAlmostEqual(sol.objective, 315 + 215 + 255)


class FactoryRule(unittest.TestCase):
    def test_both_products_ordered_means_one_changeover_and_end_on_the_other(self):
        sim = policy.simulate(two_family_instance(), tiny_setup(start="A", ab_hours=1.0), policy.PolicySettings())
        self.assertEqual(sim.moves["P", "A", "B", 1], 1)
        self.assertEqual(sim.state["P", "B", 2], 1)  # the line finishes day 1 on B

    def test_changeover_time_shares_out_scarce_hours(self):
        # Day 1: market orders 45 of each (target 25 + 20); DC orders 65 of each. 20 hours, 1 lost to the
        # changeover: 19 hours split evenly gives 9.5 cases of each.
        sim = policy.simulate(two_family_instance(capacity=20.0), tiny_setup(start="A", ab_hours=1.0), policy.PolicySettings())
        made = sim.production[sim.production["day"] == 1].set_index("product_id")["cases"]
        self.assertAlmostEqual(made["A"], 9.5)
        self.assertAlmostEqual(made["B"], 9.5)

    def test_overtime_is_used_when_orders_need_it(self):
        # Same day, with 10 overtime hours: 29 hours split evenly gives 14.5 each, 10 of it overtime.
        sim = policy.simulate(two_family_instance(capacity=20.0, overtime=True), tiny_setup(start="A", ab_hours=1.0), policy.PolicySettings())
        made = sim.production[sim.production["day"] == 1].set_index("product_id")["cases"]
        self.assertAlmostEqual(made["A"], 14.5)
        self.assertAlmostEqual(sim.overtime.set_index("day").loc[1, "hours"], 10.0)

    def test_factory_never_holds_more_than_its_storage(self):
        # Trucks carry 5 cases a day, plant storage is 12, and the DC keeps ordering. Without the
        # storage rule, made-but-unshipped stock would pile up past 12.
        inst = two_family_instance()
        inst.storage["P"] = 12.0
        net = policy.Network({"M": "D-M"}, {"D": "P-D"}, {"D-M": 1, "P-D": 1})
        sim = policy.simulate(inst, tiny_setup(), replace(policy.PolicySettings(), truck_capacity=5.0), network=net)
        plant = sim.inventory[sim.inventory["node_id"] == "P"].groupby("day")["cases"].sum()
        self.assertLessEqual(plant.max(), 12.0 + 1e-9)
        self.assertAlmostEqual(plant.max(), 12.0)  # it does fill up, so the rule is what holds it there

    def test_only_the_current_product_means_no_changeover(self):
        sim = policy.simulate(two_family_instance(demand_b=0.0), tiny_setup(start="A"), policy.PolicySettings())
        self.assertEqual(sum(sim.moves.values()), 0)


class TransportRule(unittest.TestCase):
    def test_fixed_trucks_cap_shipments_and_are_paid_every_day(self):
        inst = two_family_instance()
        net = policy.Network({"M": "D-M"}, {"D": "P-D"}, {"D-M": 1, "P-D": 1})
        sim = policy.simulate(inst, tiny_setup(), replace(policy.PolicySettings(), truck_capacity=50.0), network=net)
        self.assertLessEqual(sim.loads["cases"].max(), 50.0 + 1e-9)
        self.assertEqual(sim.trips, {"D-M": 3, "P-D": 3})  # days 1-3 can arrive by day 4

    def test_dock_limit_caps_receipts(self):
        sim = policy.simulate(two_family_instance(dock=30.0), tiny_setup(), policy.PolicySettings())
        self.assertLessEqual(sim.loads["cases"].max(), 30.0 + 1e-9)

    def test_truck_count_sized_to_mean_flow(self):
        inst = two_family_instance()
        net = policy.build_network(inst, {}, truck_capacity=15.0)
        self.assertEqual(net.trucks["D-M"], 2)  # 20 cases a day on 15-case trucks
        self.assertEqual(net.trucks["P-D"], 2)

    def test_whole_truck_cost_charges_every_scheduled_trip(self):
        inst = examples.trace_instance()
        sim = policy.simulate(inst, tiny_setup(start="A"), policy.PolicySettings())
        sol = costing.as_solution(inst, tiny_setup(start="A"), sim)
        total, parts = costing.whole_truck_cost(sol, sim, {"P-D": 0.25, "D-M": 0.25}, {"P-D": 100.0, "D-M": 200.0})
        self.assertEqual(sim.trips, {"P-D": 4, "D-M": 4})
        self.assertAlmostEqual(parts["transport"], 0.25 * 150 + 4 * 100 + 4 * 200)


class ClosingValue(unittest.TestCase):
    def test_values_by_location(self):
        # Make at 3; P-D costs 1 and D-M costs 2. So a case is worth 3 at P, 4 at D and 6 at M.
        from northstar import closing_value
        values = closing_value.unit_values(examples.trace_instance())
        self.assertEqual((values["P", "A"], values["D", "A"], values["M", "A"]), (3.0, 4.0, 6.0))

    def test_closing_value_of_the_trace(self):
        # Day 5 ends with M 25, D 40, P 20: 25 x 6 + 40 x 4 + 20 x 3 = 370. Target at M is 5, so 20 + 40 + 20 = 80 above.
        from northstar import closing_value
        inst = examples.trace_instance()
        sim = policy.simulate(inst, tiny_setup(start="A"), policy.PolicySettings())
        result = closing_value.evaluate(inst, sim.inventory)
        self.assertAlmostEqual(result["closing_stock_value"], 370.0)
        self.assertAlmostEqual(result["ending_surplus_cases"], 80.0)
        self.assertAlmostEqual(result["ending_shortfall_cases"], 0.0)

    def test_cheapest_route_sets_the_value(self):
        # Two plants: P2 makes at 5 but its lane to D costs 0.5, so D is worth min(3 + 1, 5 + 0.5) = 4.
        from northstar import closing_value
        from northstar.milp.examples import tiny_instance
        inst = tiny_instance(3, {}, plants=("P1", "P2"))
        inst.unit_cost[("P2", "A")] = 5.0
        inst.lanes["P2-D"] = Lane("P2", "D", 1, 0.5)
        self.assertEqual(closing_value.unit_values(inst)["D", "A"], 4.0)


class FaultsAreCaught(unittest.TestCase):
    def test_a_conservation_fault_is_caught(self):
        inst = examples.trace_instance()
        sim = policy.simulate(inst, tiny_setup(start="A"), policy.PolicySettings())
        sim.production.loc[0, "cases"] += 5.0
        sol = costing.as_solution(inst, tiny_setup(start="A"), sim)
        self.assertIn("plant and DC stock balances hold every day", [c.name for c in validation.validate(inst, tiny_setup(start="A"), sol, require_proof=False) if not c.passed])

    def test_negative_stock_is_caught(self):
        inst = examples.trace_instance()
        sim = policy.simulate(inst, tiny_setup(start="A"), policy.PolicySettings())
        sim.inventory.loc[0, "cases"] = -1.0
        sol = costing.as_solution(inst, tiny_setup(start="A"), sim)
        self.assertIn("inventory are not negative", [c.name for c in validation.validate(inst, tiny_setup(start="A"), sol, require_proof=False) if not c.passed])


if __name__ == "__main__":
    unittest.main()
