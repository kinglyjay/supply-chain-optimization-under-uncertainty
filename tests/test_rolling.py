"""Task 9 (Layer 8): rolling-horizon simulator. Answers were worked out by hand first.

Tiny network (Task 5): plant P, DC D, market M, families A and B, lanes P-D and D-M of 1 day. A case costs
3 to make and 1 + 2 to move; holding 1 at the plant, 2 at the DC, 0 at the market; a lost case costs 100.
Late delivery: penalties 0/2/4/7, churn 0/2/5/12%, CLV 100.
"""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from northstar.integrated.examples import tiny_resources  # noqa: E402
from northstar.lp.data import LateDelivery  # noqa: E402
from northstar.milp.examples import A, B, tiny_instance, tiny_setup  # noqa: E402
from northstar.rolling import experiments as ex, policies, simulator as sim, window as win  # noqa: E402

S = {"engine": "highs", "threads": None, "mip_gap": 1e-9, "shift_tiebreak": 0.0, "fill_penalty_price_multiple": 1.0}


def tiny(horizon, demand):
    base = tiny_instance(horizon, demand, capacity=100.0, penalty=100.0)
    inst = replace(base, options=replace(base.options, market_stock=True, trip_cost_share=False, late_delivery=True),
                   holding_cost={**base.holding_cost, ("M", A): 0.0, ("M", B): 0.0}, storage={**base.storage, "M": 1000.0},
                   late=LateDelivery(3, (0.0, 2.0, 4.0, 7.0), (0.0, 0.02, 0.05, 0.12), {("M", f): 100.0 for f in (A, B)}))
    return inst


def plan(make=None, ship=None, start=A, end=A, workers=0):
    return {"make": make or {}, "start_state": {"P": start}, "end_state": {"P": end}, "changeovers": {}, "workers": {("P", 1): workers},
            "shifts": {("P", 1): 1 if workers else 0}, "overtime": {"P": 0.0}, "ship": ship or {}, "trips": {}}


class Serving(unittest.TestCase):
    def test_oldest_first_then_today(self):
        """Day 3: 10 in stock, 4 owed from day 1 (2 days late), 8 demanded today. Serve the 4 late (penalty 4 + 5% x 100 = 9
        each, 36), then 6 of today's 8 on time; 2 wait. No loss."""
        inst = tiny(5, {})
        stock = {("M", A): 10.0, ("M", B): 0.0}
        rec = sim._day_record(3)
        backlog = sim.serve_markets(inst, stock, [["M", A, 1, 4.0]], {("M", A): 8.0}, 3, rec)
        self.assertAlmostEqual(rec["late"] + rec["churn"], 36.0)
        self.assertAlmostEqual(rec["on_time"], 6.0)
        self.assertEqual(backlog, [["M", A, 3, 2.0]])
        self.assertAlmostEqual(stock["M", A], 0.0)

    def test_three_days_late_is_lost(self):
        """An order 3 days late that still can't be served is lost: 5 cases x 100."""
        inst = tiny(6, {})
        rec = sim._day_record(4)
        backlog = sim.serve_markets(inst, {("M", A): 0.0, ("M", B): 0.0}, [["M", A, 1, 5.0]], {}, 4, rec)
        self.assertEqual(backlog, [])
        self.assertAlmostEqual(rec["lost_sales"], 500.0)


class Executing(unittest.TestCase):
    def test_outage_stops_planned_production(self):
        """A plan to make 10 on an outage day makes nothing, pays no changeover, and the line keeps its setup (R4)."""
        inst, setup = tiny(4, {}), tiny_setup()
        res = tiny_resources(inst, truck=100.0, pd_trip=0.0, dm_trip=0.0)
        state = sim.initial_state(inst, setup)
        p = plan(make={("P", B): 10.0}, start=B, end=B)
        p["changeovers"] = {("P", A, B): 1}
        new, rec = sim.execute_day(inst, setup, res, state, p, {}, {"P": 0.0})
        self.assertAlmostEqual(rec["production_cases"], 0.0)
        self.assertEqual(rec["changeovers"], 0)
        self.assertEqual(new.line["P"], A)

    def test_shipments_limited_to_stock_in_proportion(self):
        """Plant holds 6 of A; the plan ships 9 (it expected more). Only 6 go. Trucks: 1 trip at 5."""
        inst, setup = tiny(4, {}), tiny_setup()
        res = tiny_resources(inst, truck=100.0, pd_trip=5.0, dm_trip=7.0)
        state = sim.initial_state(inst, setup)
        state.stock["P", A] = 6.0
        new, rec = sim.execute_day(inst, setup, res, state, plan(ship={("P-D", A): 9.0}), {}, {"P": 1.0})
        self.assertAlmostEqual(rec["cases_shipped"], 6.0)
        self.assertAlmostEqual(rec["trips"], 5.0)
        self.assertEqual(new.pipeline, [("P-D", A, 1, 2, 6.0)])

    def test_premium_trucks_beyond_the_fleet(self):
        """Fleet of 1. One truck sent yesterday is still out (2-day round trip); today another goes: 1 premium truck at 20."""
        inst, setup = tiny(4, {}), tiny_setup()
        res = tiny_resources(inst, truck=100.0, fleet=1, max_extra=2, premium=20.0, pd_trip=0.0)
        state = sim.initial_state(inst, setup)
        state.day = 2
        state.trucks_out = [("P-D", 1, 1)]
        state.stock["P", A] = 5.0
        _, rec = sim.execute_day(inst, setup, res, state, plan(ship={("P-D", A): 5.0}), {}, {"P": 1.0})
        self.assertEqual(rec["premium_trucks"], 1)
        self.assertAlmostEqual(rec["premium"], 20.0)


class Window(unittest.TestCase):
    def test_window_maps_pipeline_backlog_and_busy_trucks(self):
        """Day 3, window of 2: a shipment arriving day 4 is window day 2; a truck sent on day 2 (1-day lane) is busy on
        window day 1 only; an order due day 1 enters as 2 days late."""
        inst, setup = tiny(6, {}), tiny_setup()
        res = tiny_resources(inst, truck=100.0)
        state = win.State(3, sim.initial_state(inst, setup).stock, [("D-M", A, 3, 4, 7.0)], {"P": A}, [("P-D", 2, 1)], [["M", A, 1, 4.0]], [])
        fc = {("M", f, t): 1.0 for f in (A, B) for t in range(1, 7)}
        inst_w, _, _, frac, busy, backlog, real = win.window_instance(inst, setup, res, 3, 2, fc, state)
        self.assertEqual(inst_w.periods, [1, 2])
        self.assertEqual(real, {1: 3, 2: 4})
        self.assertEqual(inst_w.initial_pipeline, {("D-M", A, 2): 7.0})
        self.assertEqual(busy, {1: 1, 2: 0})
        self.assertEqual(backlog, [("M", A, 2, 4.0)])

    def test_planner_sees_forecast_not_realized_demand(self):
        """The window's demand is whatever forecast is passed in, never realized demand (no look-ahead)."""
        inst, setup = tiny(4, {(A, 3): 5}), tiny_setup()
        res = tiny_resources(inst, truck=100.0)
        fc = {("M", f, t): (2.0 if f == A else 0.0) for f in (A, B) for t in range(1, 5)}
        inst_w, *_ = win.window_instance(inst, setup, res, 2, 3, fc, sim.initial_state(inst, setup))
        self.assertTrue(all(v == (2.0 if k[1] == A else 0.0) for k, v in inst_w.demand.items()))

    def test_forecast_learning(self):
        """Ratio 1, weight 0.3, forecast 10, actual 15: 0.7 x 1 + 0.3 x 1.5 = 1.15."""
        r = policies.update_ratio({("M", A): 1.0}, {("M", A, 1): 10.0}, {("M", A, 1): 15.0}, 1, 0.3)
        self.assertAlmostEqual(r["M", A], 1.15)


class EndToEnd(unittest.TestCase):
    def test_rolling_run_balances(self):
        """4 days, demand of A on days 3 and 4, realized 20% above forecast; rolling with a 2-day window. Every case of
        demand is served or lost exactly once, and cases in = cases out."""
        inst, setup = tiny(4, {(A, 3): 5, (A, 4): 5}), tiny_setup()
        res = tiny_resources(inst, truck=100.0, pd_trip=0.0, dm_trip=0.0)
        forecast = dict(inst.demand)
        realized = {k: v * 1.2 for k, v in forecast.items()}
        cfg = {"window_days": 2, "window_seconds": 60, "forecast_smoothing": 0.3}
        ledger, end = policies.run_rolling(inst, setup, res, forecast, realized, [], cfg, S)
        dem = sum(d["demand"] for d in ledger.days)
        self.assertAlmostEqual(dem, 12.0)
        self.assertAlmostEqual(sum(d["on_time"] + d["late_cases"] + d["lost_cases"] for d in ledger.days), dem, places=6)
        cin, cout = ex.conservation(inst, ledger, end)
        self.assertAlmostEqual(cin, cout, places=6)
        self.assertEqual(len(ledger.solves), 4)

    def test_shorter_horizon_run(self):
        """The 14-day case in miniature: a 5-day instance cut to 3 days (lp truncate), demand on days 2-5. The experiment keeps
        only days 1-3 of the realized month (H1); rolling makes 3 solves, faces 6 cases (days 2-3, x 1.2) and keeps exact accounts."""
        from types import SimpleNamespace

        from northstar.lp.data import truncate

        inst5, setup = tiny(5, {(A, 2): 2.5, (A, 3): 2.5, (A, 4): 5, (A, 5): 5}), tiny_setup()
        inst = truncate(inst5, 3)
        self.assertEqual(inst.horizon, 3)
        self.assertIsNotNone(inst.late)
        res = tiny_resources(inst, truck=100.0, pd_trip=0.0, dm_trip=0.0)
        scen = [SimpleNamespace(id=1, demand=dict(inst5.demand))]
        cfg = {"base_scenario": 1, "experiments": {"up": {"demand_multiplier": 1.2, "outages": []}}, "window_days": 2, "window_seconds": 60, "forecast_smoothing": 0.3}
        realized, outs = ex.experiment_inputs(cfg, scen, inst.horizon)["up"]
        self.assertTrue(all(k[2] <= 3 for k in realized))
        self.assertAlmostEqual(sum(realized.values()), 6.0)
        self.assertEqual(len(ex.experiment_inputs(cfg, scen)["up"][0]), len(inst5.demand))
        ledger, end = policies.run_rolling(inst, setup, res, dict(inst.demand), realized, outs, cfg, S)
        self.assertEqual(len(ledger.solves), 3)
        dem = sum(d["demand"] for d in ledger.days)
        self.assertAlmostEqual(dem, 6.0)
        self.assertAlmostEqual(sum(d["on_time"] + d["late_cases"] + d["lost_cases"] for d in ledger.days), dem, places=6)
        cin, cout = ex.conservation(inst, ledger, end)
        self.assertAlmostEqual(cin, cout, places=6)


if __name__ == "__main__":
    unittest.main()
