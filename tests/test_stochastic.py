"""Task 7 (Layer 6): two-stage stochastic model. Hand-worked answers come first; see stochastic/examples.py.

Tiny network: plant P, DC D, market M, family A, lanes of 1 day. A case costs 6 to make and move, a lost
case 16, a worker 8 a day for 4 line hours. Trips are free, so workers and shifts carry stage 1.
"""
import math
import shutil
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pyomo.environ as pyo  # noqa: E402

from northstar.data import generate  # noqa: E402
from northstar.integrated import examples as int_examples, model as int_model  # noqa: E402
from northstar.lp import data as lp_data  # noqa: E402
from northstar.milp import solver  # noqa: E402
from northstar.stochastic import examples as ex, model as sm, results as sr, risk, scenarios as sc, solve as ss, validation as sv  # noqa: E402

S = ex.SETTINGS


def solve_all(e):
    ev = ss.solve_ev(e.instance, e.setup, e.resources, e.scenarios, S)
    eev = ss.evaluate(e.instance, e.setup, e.resources, e.scenarios, ev.stage1, S)
    ws = ss.wait_and_see(e.instance, e.setup, e.resources, e.scenarios, S)
    sp = ss.solve_sp(e.instance, e.setup, e.resources, e.scenarios, S, start=eev)
    return ev, eev, ws, sp


EXAMPLES = ex.all_examples()
SOLVED = {e.name: solve_all(e) for e in EXAMPLES}


def failed(checks):
    return [c.name for _, c in checks if not c.passed]


class HandExamples(unittest.TestCase):
    def test_uncertain_demand_values(self):
        e = EXAMPLES[0]
        vals = ss.values(*SOLVED[e.name])
        for k, want in e.expected.items():
            self.assertAlmostEqual(vals[k], want, places=6, msg=k)

    def test_outage_values(self):
        e = EXAMPLES[1]
        vals = ss.values(*SOLVED[e.name])
        for k, want in e.expected.items():
            self.assertAlmostEqual(vals[k], want, places=6, msg=k)

    def test_ordering_ws_sp_eev(self):
        for e in EXAMPLES:
            vals = ss.values(*SOLVED[e.name])
            self.assertTrue(all(c.passed for c in sv.ordering_checks(vals)), e.name)

    def test_every_plan_passes_independent_checks(self):
        for e in EXAMPLES:
            ev, eev, ws, sp = SOLVED[e.name]
            for prob, shared in ((eev, True), (ws, False), (sp, True)):
                self.assertEqual(failed(sv.validate_problem(e.instance, e.setup, e.resources, e.scenarios, prob, S, shared)), [], f"{e.name} {prob.name}")


class Nonanticipativity(unittest.TestCase):
    def test_sp_stage1_identical_across_scenarios(self):
        e = EXAMPLES[0]
        sp = SOLVED[e.name][3]
        a, b = (sm.stage1_values(sp.runs[s.id].model) for s in e.scenarios)
        self.assertEqual(a, b)
        self.assertEqual(sum(a["workers"].values()), 2)  # staffed for the high case

    def test_without_nonanticipativity_stage1_differs(self):
        e = EXAMPLES[0]
        ws = SOLVED[e.name][2]
        workers = [sum(sm.stage1_values(ws.runs[s.id].model)["workers"].values()) for s in e.scenarios]
        self.assertEqual(workers, [1, 2])  # each scenario picks its own staffing

    def test_sp_is_not_independent_copies(self):
        """Dropping the nonanticipativity rows turns SP into WS: the links are what make it a stochastic program."""
        e = EXAMPLES[0]
        blocks = {s.id: ss._block(e.instance, e.setup, e.resources, s, S, integer=True) for s in e.scenarios}
        sp = sm.build_sp(blocks, {s.id: s.probability for s in e.scenarios})
        sp.nonanticipativity.deactivate()
        for v in sp.component_data_objects(pyo.Var, descend_into=False):
            v.fix(0)  # the free root no longer matters
        r = solver.solve(sp, 60, 1e-9)
        self.assertAlmostEqual(r.objective, e.expected["WS"], places=6)

    def test_validator_catches_broken_nonanticipativity(self):
        e = EXAMPLES[0]
        sp = SOLVED[e.name][3]
        m = sp.runs[e.scenarios[1].id].model
        key = next(k for k in m.workers if pyo.value(m.workers[k]) > 0.5)
        old = m.workers[key].value
        m.workers[key].set_value(old - 1)
        try:
            names = failed(sv.validate_problem(e.instance, e.setup, e.resources, e.scenarios, sp, S, True))
            self.assertIn("nonanticipativity: stage-1 decisions are identical in every scenario", names)
        finally:
            m.workers[key].set_value(old)


class Structure(unittest.TestCase):
    def test_one_scenario_sp_equals_its_own_model(self):
        """Week 10 milestone: with one scenario, the stochastic program is the deterministic model."""
        e = EXAMPLES[0]
        one = [replace(e.scenarios[1], probability=1.0)]
        sp = ss.solve_sp(e.instance, e.setup, e.resources, one, S)
        alone = ss.wait_and_see(e.instance, e.setup, e.resources, one, S)
        self.assertAlmostEqual(sp.expected, alone.expected, places=6)
        self.assertAlmostEqual(sp.expected, 58.0, places=6)  # 7 cases x 6 + 2 workers x 8

    def test_scenario_model_reproduces_layer5(self):
        """With no outage and trucks that round naturally, a scenario's model costs what Layer 5 costs."""
        e = EXAMPLES[0]
        inst = sc.scenario_instance(e.instance, e.scenarios[1])
        m5 = int_model.build_integrated(inst, e.setup, e.resources, shift_tiebreak=0.0)
        r5 = solver.solve(m5, 60, 1e-9)
        alone = ss.wait_and_see(e.instance, e.setup, e.resources, [replace(e.scenarios[1], probability=1.0)], S)
        self.assertAlmostEqual(alone.expected, r5.objective, places=6)

    def test_outage_stops_production(self):
        e = EXAMPLES[1]
        out = e.scenarios[1]
        for prob in SOLVED[e.name][1:]:
            m = prob.runs[out.id].model
            self.assertAlmostEqual(sum(pyo.value(m.make["P", f, 2]) for f in e.instance.families), 0.0, places=6, msg=prob.name)

    def test_validator_catches_production_during_outage(self):
        e = EXAMPLES[1]
        out = e.scenarios[1]
        m = SOLVED[e.name][2].runs[out.id].model
        m.make["P", "A", 2].set_value(1.0)
        try:
            names = [c.name for c in sv.validate_scenario(e.instance, e.setup, e.resources, out, m, S) if not c.passed]
            self.assertIn("production and changeovers fit the reduced hours on outage days", names)
        finally:
            m.make["P", "A", 2].set_value(0.0)

    def test_validator_catches_wrong_probabilities(self):
        e = EXAMPLES[0]
        bad = [replace(e.scenarios[0], probability=0.7), e.scenarios[1]]
        names = failed(sv.validate_problem(e.instance, e.setup, e.resources, bad, SOLVED[e.name][3], S, True))
        self.assertIn("scenario probabilities sum to 1", names)

    def test_validator_catches_extra_trips_without_premium_trucks(self):
        e = EXAMPLES[0]
        m = SOLVED[e.name][3].runs[1].model
        key = next(iter(m.extra_trips))
        m.extra_trips[key].set_value(1.0)
        m.trips[key].set_value(m.trips[key].value + 1.0)
        try:
            names = [c.name for c in sv.validate_scenario(e.instance, e.setup, e.resources, e.scenarios[0], m, S) if not c.passed]
            self.assertIn("extra trips each day fit in the premium trucks hired", names)
        finally:
            m.extra_trips[key].set_value(0.0)
            m.trips[key].set_value(m.trips[key].value - 1.0)


class SoftFillRate(unittest.TestCase):
    def test_shortfall_below_95_is_priced(self):
        """One scenario, demand 7, no workers allowed: all 7 lost. Target 95% allows 0.35, so 6.65 cases short at 16."""
        e = EXAMPLES[0]
        inst = replace(e.instance, fill_rate={"M": 0.95})
        res = replace(e.resources, max_workers={k: 0 for k in e.resources.max_workers})
        one = [replace(e.scenarios[1], probability=1.0)]
        ws = ss.wait_and_see(inst, e.setup, res, one, S)
        self.assertAlmostEqual(ws.expected, 7 * 16 + 6.65 * 16, places=6)
        self.assertEqual(failed(sv.validate_problem(inst, e.setup, res, one, ws, S, False)), [])


class Rounding(unittest.TestCase):
    def test_rounding_up_extra_trips(self):
        """0.4 of an extra trip on P-D day 1 rounds to 1 trip (+0.6 x 5). That truck is out on days 1 and 2 (lead time 1,
        out and back), so premium trucks rise from 0.4 to 1 on day 1 and from 0 to 1 on day 2: (0.6 + 1) x 20 = 32."""
        e = EXAMPLES[0]
        res = int_examples.tiny_resources(e.instance, truck=100.0, max_extra=2, premium=20.0, pd_trip=5.0, dm_trip=7.0)
        m = sm.build_scenario(sc.scenario_instance(e.instance, e.scenarios[0]), e.setup, res, e.scenarios[0].capacity_fraction(["P"], e.instance.periods), S)
        for v in m.component_data_objects(pyo.Var):
            v.set_value(0.0)
        m.extra_trips["P-D", 1].set_value(0.4)
        m.extra_trucks[1].set_value(0.4)
        out = sv.rounding(e.instance, res, m)
        self.assertAlmostEqual(out["added_trip_cost"], 0.6 * 5, places=9)
        self.assertAlmostEqual(out["added_premium_cost"], 1.6 * 20, places=9)
        self.assertTrue(out["fits_limit"])


class WholeTrucks(unittest.TestCase):
    def test_whole_truck_reevaluation(self):
        """No owned fleet, so every trip is an extra trip on a premium truck (20 a day, out 2 days per 1-day lane).
        8 cases due day 3 (2 workers, 48 + 16). Continuous: 0.8 of a truck per lane (4 + 5.6) and 3.2 premium
        truck-days (64): 137.6. Whole trucks: 1 per lane (12) and 4 premium truck-days (80): 156."""
        base = ex._inst(3)
        inst = replace(base, shortage_penalty={k: 100.0 for k in base.shortage_penalty})
        res = int_examples.tiny_resources(inst, truck=10.0, fleet=0, max_extra=2, premium=20.0, pd_trip=5.0, dm_trip=7.0)
        one = [sc.Scenario(1, 1.0, ex._demand(inst, 8, 3))]
        setup = ex.tiny_setup(start="A")
        cont = ss.wait_and_see(inst, setup, res, one, S)
        self.assertAlmostEqual(cont.expected, 137.6, places=6)
        whole = ss.evaluate(inst, setup, res, one, sm.stage1_values(cont.runs[1].model), S, whole=True)
        self.assertAlmostEqual(whole.expected, 156.0, places=6)
        self.assertEqual(failed(sv.validate_problem(inst, setup, res, one, whole, S, True)), [])


class GroupPlans(unittest.TestCase):
    def test_group_plans_are_scored_on_every_scenario(self):
        """Example S1 with one-scenario groups. Group {low} picks 1 worker, which scores 47 on both scenarios (the EEV
        plan). Group {high} picks 2 workers, which scores 40 on both: the SP plan, found without solving the full SP."""
        e = EXAMPLES[0]
        ev, eev = SOLVED[e.name][0], SOLVED[e.name][1]
        out = ss.group_candidates(e.instance, e.setup, e.resources, e.scenarios, {**S, "group_seconds": 60}, [[1], [2]], eev)
        scores = {g: scored.expected for g, ids, small, scored in out}
        self.assertAlmostEqual(scores[1], 47.0, places=6)
        self.assertAlmostEqual(scores[2], 40.0, places=6)
        for g, ids, small, scored in out:
            self.assertEqual(sorted(scored.runs), [1, 2])  # scored on all scenarios, not just the group
            self.assertEqual(failed(sv.validate_problem(e.instance, e.setup, e.resources, e.scenarios, scored, S, True)), [])


class Parallel(unittest.TestCase):
    def test_parallel_matches_one_at_a_time(self):
        """Two worker processes give exactly the same EEV, WS and group results as one at a time."""
        for e in EXAMPLES:
            ev = SOLVED[e.name][0]
            seq = {**S, "parallel_workers": 1, "group_seconds": 60}
            par = {**S, "parallel_workers": 2, "threads_per_solve": 1, "group_workers": 2, "group_seconds": 60}
            for setting in (seq, par):
                eev = ss.evaluate(e.instance, e.setup, e.resources, e.scenarios, ev.stage1, setting)
                ws = ss.wait_and_see(e.instance, e.setup, e.resources, e.scenarios, setting)
                groups = ss.group_candidates(e.instance, e.setup, e.resources, e.scenarios, setting, [[1], [2]], eev)
                setting["out"] = (round(eev.expected, 9), round(ws.expected, 9), [round(p.expected, 9) for *_, p in groups], [p.stage1 for *_, p in groups])
                self.assertEqual(failed(sv.validate_problem(e.instance, e.setup, e.resources, e.scenarios, eev, S, True)), [])
            self.assertEqual(seq["out"], par["out"], e.name)


class CVaR(unittest.TestCase):
    def test_cvar_by_hand(self):
        """Costs 10, 20, 30, 40, each 1/4. 95%: the tail (5%) sits inside 40, so 40. 50%: the worst two, 35.
        75%: exactly the worst one, 40. 60%: 40 for 25% and 30 for 15% of a 40% tail, so 36.25."""
        c, p = [10, 20, 30, 40], [0.25] * 4
        self.assertAlmostEqual(risk.cvar(c, p, 0.95), 40.0)
        self.assertAlmostEqual(risk.cvar(c, p, 0.50), 35.0)
        self.assertAlmostEqual(risk.cvar(c, p, 0.75), 40.0)
        self.assertAlmostEqual(risk.cvar(c, p, 0.60), 36.25)
        self.assertEqual(risk.var(c, p, 0.95), 40)

    def test_thirty_equal_scenarios_use_one_and_a_half(self):
        """30 scenarios of 1/30: 95% CVaR = (worst + half the second worst) / 1.5."""
        c = list(range(1, 31))
        self.assertAlmostEqual(risk.cvar(c, [1 / 30] * 30, 0.95), (30 + 0.5 * 29) / 1.5, places=9)

    def test_rockafellar_uryasev_minimum_is_cvar(self):
        """The RU function eta + E[(C - eta)+] / (1 - alpha), minimized over eta on a fine grid, equals CVaR."""
        c, p = [5.0, 9.0, 12.0, 30.0, 31.0], [0.3, 0.3, 0.2, 0.15, 0.05]
        for alpha in (0.5, 0.8, 0.9, 0.95):
            grid = min(risk.ru_value(c, p, alpha, eta / 100) for eta in range(0, 4000))
            self.assertAlmostEqual(grid, risk.cvar(c, p, alpha), places=6, msg=alpha)

    def test_cvar_model_switches_plan(self):
        """Demand 1 (prob 0.8) or 7 (0.2). 1 worker: 14 / 80, E 27.2, CVaR95 80. 2 workers: 22 / 58, E 29.2, CVaR95 58.
        lambda 0 picks 1 worker (27.2); lambda 0.25 picks 2 workers: 29.2 + 0.25 x 58 = 43.7 < 27.2 + 20 = 47.2."""
        e = EXAMPLES[0]
        scen = [replace(e.scenarios[0], probability=0.8), replace(e.scenarios[1], probability=0.2)]
        sp0 = ss.solve_sp(e.instance, e.setup, e.resources, scen, S)
        self.assertAlmostEqual(sp0.expected, 27.2, places=6)
        self.assertEqual(sum(sp0.stage1["workers"].values()), 1)
        sp1 = ss.solve_sp(e.instance, e.setup, e.resources, scen, S, lam=0.25, alpha=0.95)
        self.assertEqual(sum(sp1.stage1["workers"].values()), 2)
        self.assertAlmostEqual(sp1.extra["objective"], 43.7, places=6)
        model = sp1.extra["model"]
        costs = [ss.scenario_cost(sp1.runs[x.id]) for x in scen]
        self.assertAlmostEqual(pyo.value(model.cvar), risk.cvar(costs, [0.8, 0.2], 0.95), places=6)  # RU in the model = direct CVaR
        self.assertAlmostEqual(pyo.value(model.cvar), 58.0, places=6)


class SaveLoad(unittest.TestCase):
    def test_round_trip_keeps_plan_and_checks(self):
        e = EXAMPLES[1]
        sp = SOLVED[e.name][3]
        folder = Path(tempfile.mkdtemp())
        try:
            sr.save_problem(sp, folder / "sp.json.gz")
            back = sr.load_problem(folder / "sp.json.gz", e.instance, e.setup, e.resources, e.scenarios, S)
            self.assertAlmostEqual(back.expected, sp.expected, places=9)
            self.assertEqual(back.stage1, sp.stage1)
            self.assertEqual(failed(sv.validate_problem(e.instance, e.setup, e.resources, e.scenarios, back, S, True)), [])
        finally:
            shutil.rmtree(folder)


class FullData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = generate.load_config(ROOT)
        cls.inst = lp_data.load_instance(ROOT, cls.config)
        cls.scen = sc.load_scenarios(ROOT, cls.config)

    def test_thirty_scenarios_summing_to_one(self):
        self.assertEqual(len(self.scen), 30)
        self.assertAlmostEqual(sum(s.probability for s in self.scen), 1.0, places=12)

    def test_six_outages_of_two_to_four_days(self):
        outs = [s.outage for s in self.scen if s.outage]
        self.assertEqual(len(outs), 6)
        self.assertTrue(all(2 <= o.end - o.start + 1 <= 4 for o in outs))

    def test_twenty_scenario_fallback_rescales(self):
        twenty = sc.load_scenarios(ROOT, self.config, count=20)
        self.assertEqual([s.id for s in twenty], list(range(1, 21)))
        self.assertAlmostEqual(sum(s.probability for s in twenty), 1.0, places=12)

    def test_mean_scenario_expected_hours(self):
        """P1 is down on day 13 in scenarios 5 and 25 (2 of 30), so it keeps 28/30 of its hours on average."""
        _, frac = sc.mean_scenario(self.scen, self.inst.plants, self.inst.periods)
        self.assertAlmostEqual(frac["P1", 13], 28 / 30, places=12)
        self.assertAlmostEqual(frac["P1", 1], 1.0, places=12)

    def test_tree_has_root_and_thirty_leaves(self):
        tree = sc.tree_table(self.scen)
        self.assertEqual(len(tree), 31)
        self.assertEqual(int((tree["parent"] == "root").sum()), 30)


class Engines(unittest.TestCase):
    def test_unknown_engine_rejected(self):
        m = pyo.ConcreteModel()
        m.x = pyo.Var(bounds=(0, 1))
        m.total_cost = pyo.Objective(expr=m.x)
        with self.assertRaises(ValueError):
            solver.solve(m, engine="nonesuch")

    @unittest.skipIf(shutil.which("cplex"), "CPLEX is installed here")
    def test_missing_cplex_explains_itself(self):
        m = pyo.ConcreteModel()
        m.x = pyo.Var(bounds=(0, 1))
        m.total_cost = pyo.Objective(expr=m.x)
        with self.assertRaisesRegex(RuntimeError, "cplex executable"):
            solver.solve(m, engine="cplex")


if __name__ == "__main__":
    unittest.main()
