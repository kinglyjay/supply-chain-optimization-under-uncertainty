"""Project test log: records every test with its conditions, values and interpretation.

Each record has the same fields:
    stage, test_id, test, conditions, expected, obtained, result, interpretation, evidence

Results:
    PASS / FAIL   a check with a pass rule
    RECORDED      a measurement or experiment, with no pass rule
    NOT RUN       a test that could not be executed
"""
import csv
import json
import time
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

FIELDS = ["stage", "section", "test_id", "test", "conditions", "expected", "obtained", "result", "interpretation", "evidence"]
STAGES = {
    "T1": "Task 1: data",
    "T2": "Task 2: Layer 1 LP",
    "T3": "Task 3: Layer 2 duality and sensitivity",
    "T4": "Task 4: Layer 3 revised simplex",
    "T5": "Task 5: Layer 4 lot-sizing MILP",
    "W5": "Week 5: siloed baseline",
    "T6": "Task 6: Layer 5 integrated MILP",
    "AT1": "Additional Task 1: late delivery and churn",
    "T7": "Task 7: Layer 6 two-stage stochastic",
    "T8": "Task 8: Layer 7 CVaR risk-averse",
    "T9": "Task 9: Layer 8 rolling horizon",
    "T10": "Task 10: dynamic programming and scalability",
    "H14": "The 14-day case",
    "FR": "Diagnostic: fill-rate constraint",
    "EX": "Excel model",
    "UT": "Unit tests",
    "RUN": "This run",
}


def _short(value, limit=160):
    text = repr(value) if not isinstance(value, str) else value
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit] + "..."


# ---- Unit tests, with the values each assertion really compared ------------------------------

_current = []  # stack of value lists, so a test can run a test without mixing their values


def _wrap(name, original):
    def wrapper(self, *args, **kwargs):
        if _current:
            shown = ", ".join(_short(a) for a in args[:2])
            _current[-1].append(f"{name}({shown})")
        return original(self, *args, **kwargs)

    wrapper.__wrapped__ = original
    return wrapper


def _wrap_function(name, original):
    def wrapper(*args, **kwargs):
        if _current:
            if name == "assert_allclose":
                difference = float(np.max(np.abs(np.asarray(args[0], dtype=float) - np.asarray(args[1], dtype=float))))
                _current[-1].append(f"assert_allclose(largest difference {difference:.3e})")
            else:
                _current[-1].append(f"{name}(frames compared)")
        return original(*args, **kwargs)

    wrapper.__wrapped__ = original
    return wrapper


class _RecordingResult(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.records = {}
        self._started = {}

    def startTest(self, test):
        super().startTest(test)
        self._started[test.id()] = time.perf_counter()
        _current.append([])

    def _store(self, test, outcome, message=""):
        entry = self.records.setdefault(test.id(), {"id": test.id(), "outcome": "PASS", "message": "", "values": [], "seconds": 0.0})
        if outcome != "PASS":
            entry["outcome"] = outcome
            entry["message"] = (entry["message"] + " " + message).strip()[:600]

    def stopTest(self, test):
        values = _current.pop()
        self._store(test, "PASS")
        entry = self.records[test.id()]
        entry["values"] = list(dict.fromkeys(values))[:12]
        entry["value_count"] = len(values)
        entry["seconds"] = time.perf_counter() - self._started[test.id()]
        super().stopTest(test)

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._store(test, "FAIL", str(err[1]))

    def addError(self, test, err):
        super().addError(test, err)
        self._store(test, "ERROR", str(err[1]))

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            self._store(test, "FAIL", f"{subtest}: {err[1]}")

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._store(test, "SKIP", reason)


def run_suite(suite):
    """Run a suite, capturing each assertion's values. Restores unittest afterwards."""
    methods = ["assertEqual", "assertAlmostEqual", "assertIn", "assertGreater", "assertGreaterEqual", "assertLess", "assertLessEqual", "assertTrue", "assertFalse", "assertIsNone", "assertNotIn"]
    saved = {m: getattr(unittest.TestCase, m) for m in methods}
    functions = [(np.testing, "assert_allclose"), (np.testing, "assert_array_equal"), (pd.testing, "assert_frame_equal")]
    saved_functions = [(owner, name, getattr(owner, name)) for owner, name in functions]
    already = getattr(saved["assertEqual"], "__wrapped__", None) is not None
    try:
        if not already:
            for m in methods:
                setattr(unittest.TestCase, m, _wrap(m, saved[m]))
            for owner, name, original in saved_functions:
                setattr(owner, name, _wrap_function("assert_allclose" if name == "assert_allclose" else name, original))
        result = _RecordingResult()
        suite.run(result)
    finally:
        if not already:
            for m in methods:
                setattr(unittest.TestCase, m, saved[m])
            for owner, name, original in saved_functions:
                setattr(owner, name, original)
    return list(result.records.values())


def short_name(test_id):
    return test_id.rsplit(".", 1)[-1]


def load_catalog(root):
    with open(Path(root) / "config" / "test_catalog.json", encoding="utf-8") as handle:
        catalog = json.load(handle)
    catalog.pop("_note", None)
    return catalog


def discover_test_ids(root):
    ids = []

    def walk(suite):
        for item in suite:
            if isinstance(item, unittest.TestSuite):
                walk(item)
            else:
                ids.append(item.id())

    walk(unittest.TestLoader().discover(str(Path(root) / "tests")))
    return ids


# ---- Collecting records from each stage's output files --------------------------------------

class Log:
    def __init__(self):
        self.records = []
        self.counters = {}

    def add(self, stage, section, test, conditions, expected, obtained, result, interpretation, evidence):
        number = self.counters[stage] = self.counters.get(stage, 0) + 1
        self.records.append({
            "stage": STAGES[stage], "section": section, "test_id": f"{stage}-{number:04d}", "test": str(test), "conditions": str(conditions),
            "expected": str(expected), "obtained": str(obtained), "result": result, "interpretation": str(interpretation), "evidence": str(evidence),
        })


def passfail(value):
    return "PASS" if value else "FAIL"


DATA_GUIDE = {
    "Files and columns": "All 13 tables exist with the agreed columns, so later stages can rely on them.",
    "Missing values": "No required value is blank.",
    "Data types": "Each column holds the agreed kind of value.",
    "Duplicate keys": "Each record is uniquely identified.",
    "Foreign keys": "Links between tables all point to real records.",
    "Node relationships": "Each kind of data sits at the right kind of site, and lanes follow plant to DC to market.",
    "Lead times": "Transit times meet the 1-2 day brief and agree with the distances.",
    "Negative values": "Costs and capacities are physically sensible.",
    "Scenario probabilities": "Scenarios form a valid probability distribution.",
    "21-day horizon": "The planning window is exactly 21 consecutive days.",
    "Disruptions": "Outages follow the brief: 2-4 days at plants, inside the horizon.",
    "Demand consistency": "Demand matches its M5 source and its documented forecast and error rules.",
    "Parameter rules": "Parameters follow the published recipe and your constraints. It shows the rules were applied, not that the values are realistic.",
    "Capacity sizing": "Limits are large enough to allow a feasible plan.",
    "Approved values": "The values you approved are the ones in the data.",
}

LP_GUIDE = {
    "Solver": "HiGHS proved this plan is optimal, rather than stopping early.",
    "Non-negativity": "No negative production, shipments, stock or lost sales.",
    "Inventory conservation": "Every case is accounted for. Stock doesn't appear or vanish.",
    "Demand satisfaction": "Each market's demand is served or counted as lost.",
    "Capacity": "The plan stays within line hours, overtime, storage and dock limits.",
    "Ending stock": "The plan finishes with the stock required for day 22.",
    "Transportation timing": "No shipment arrives earlier than its lead time allows, or after the horizon.",
    "Fill rate": "Every market gets at least its target share of demand.",
    "Objective": "The reported cost matches a separate recalculation, and a second algorithm.",
}

DUAL_GUIDE = {
    "Strong duality": "Primal and dual costs are equal, which proves both are optimal.",
    "Dual feasibility": "No move or purchase can still lower cost at these prices.",
    "Dual sign": "Prices on limits have the sign theory requires.",
    "Complementary slackness": "Only binding limits carry a price, and only worthwhile activities are used.",
}


def collect(root, config, zip_path, log):
    from northstar.data import validate
    from northstar.lp import examples

    root = Path(root)
    final, sensitivity = root / config["paths"]["final_dir"], root / config["paths"]["sensitivity_dir"]
    summary_dir = root / config["paths"]["summary_dir"]
    seed, md5 = config["seed"], config["m5_sha_md5"]

    # Task 1: dataset checks, all three datasets.
    cases = [("base", validate.load_tables(final), zip_path, "results/data_summary/validation_report.md")]
    for preset in config["sensitivity_presets"]:
        cases.append((preset, validate.load_preset(final, sensitivity, preset), None, f"results/data_summary/validation_report_{preset}.md"))
    for profile, tables, path, evidence in cases:
        for r in validate.run_all(tables, config, path, profile):
            conditions = f"Dataset: {profile}. Seed {seed}. M5 archive MD5 {md5}." + (" Totals recomputed from the raw archive." if path else "")
            obtained = r.detail if r.detail else ("Condition holds" if r.passed else "Condition doesn't hold")
            log.add("T1", f"Dataset checks: {profile}", r.name, conditions, r.name, obtained, passfail(r.passed), DATA_GUIDE.get(r.group, r.group), evidence)

    trend = pd.read_csv(summary_dir / "forecast_trend_test.csv")
    rule = "Adopt only if, for both families, RMSE falls at least 2%, the 95% bootstrap interval for the change in MSE is below 0, and absolute mean error doesn't rise."
    for r in trend.itertuples():
        if r.forecast == "current":
            log.add("T1", "Forecast trend test", f"{r.family} current forecast", f"Training data only; 104 backtest origins. {rule}", "Reference for comparison", f"RMSE {r.rmse:.5f}; mean log error {r.mean_log_error:+.5f}", "RECORDED", "Baseline error of the forecast in use.", "results/data_summary/forecast_trend_test.csv")
        else:
            log.add("T1", "Forecast trend test", f"{r.family} with {r.forecast} trend", f"Training data only; 104 backtest origins. {rule}", "Meets the rule, if the trend should be adopted", f"RMSE {r.rmse:.5f} ({r.rmse_change_pct:+.2f}%); mean log error {r.mean_log_error:+.5f}; MSE change interval [{r.mse_change_low:+.6f}, {r.mse_change_high:+.6f}]; meets rule: {r.passes}", "RECORDED", "Doesn't improve the forecast, so it isn't adopted." if not r.passes else "Meets the rule.", "results/data_summary/forecast_trend_test.csv")

    # Task 2: hand examples and LP checks.
    lp_dir = root / config["lp"]["results_dir"]
    table = pd.read_csv(lp_dir / "hand_examples.csv").set_index("Example")
    for ex in examples.all_examples():
        inst = ex.instance
        on = [k for k, v in vars(inst.options).items() if v]
        conditions = (f"{inst.horizon} days; demand on days { {t: v for (_, _, t), v in inst.demand.items() if v} }; capacity {inst.line_hours['P']}; penalty {inst.shortage_penalty['M', 'F']}; "
                      f"fill target {inst.fill_rate['M']}; plant holding {inst.holding_cost['P', 'F']}; DC holding {inst.holding_cost['D', 'F']}; options: {', '.join(on) or 'none'}")
        row = table.loc[ex.name]
        log.add("T2", "Hand-calculated examples", ex.name, conditions, f"{row['Hand answer']} (worked by hand before solving)", row["Solver answer"], passfail(row["Match"] == "Yes"), ex.lesson, "docs/lp_formulation.md, section 8")
    check = pd.read_csv(lp_dir / "infeasibility_check.csv").iloc[0]
    log.add("T2", "Feasibility", check["case"], "Full 21-day data, Task 2 options as written, nothing in transit.", check["expected"], check["status"], passfail(check["status"] == check["expected"]), "Confirms why markets open with stock: San Francisco's day 1 demand exceeds its 5% allowance.", "results/lp/infeasibility_check.csv")

    labels = {"base": "Agreed base case: truck cost per case, market stock, overtime, dock limits, opening market stock, ending stock; C = 1.75"}
    comparison = pd.read_csv(lp_dir / "case_comparison.csv")
    for r in comparison.itertuples():
        labels.setdefault(r.Case, r.Description)
    for r in pd.read_csv(lp_dir / "checks_all.csv").itertuples():
        log.add("T2", f"Solution checks: {r.case}", r.check, labels.get(r.case, r.case), r.check, r.detail if isinstance(r.detail, str) and r.detail else ("Condition holds" if r.passed else "Condition doesn't hold"), passfail(r.passed), LP_GUIDE.get(r.group, r.group), "results/lp/checks_all.csv")
    for r in comparison.itertuples():
        log.add("T2", "Case results", r.Case, r.Description, "Measurement", f"Total {r._3:,.2f} CU ({r._4:+.2f}% vs. base); production {r.Production:,.0f}; holding {r.Holding:,.0f}; transport {r.Transport:,.0f}; shortage {r.Shortage:,.0f}; overtime {r.Overtime:,.0f}", "RECORDED", "Shows how much this choice affects cost.", "results/lp/case_comparison.csv")
    literal = comparison[comparison["Case"] == "task2_literal"]["Total cost"].iloc[0]
    log.add("T2", "Regression", "Earlier Task 2 version reproduces its result", "Task 2 options as written, with a day 1 pipeline.", "289,562.18", f"{literal:,.2f}", passfail(abs(literal - 289562.18) < 0.01), "Later changes didn't alter the earlier model's logic.", "results/lp/case_comparison.csv")
    routes = pd.read_csv(lp_dir / "route_ties.csv")
    for r in routes.itertuples():
        log.add("T2", "Route test", r.Case, "Earlier flat-cost version; the second row holds cost fixed and minimizes road miles.", "Measurement", f"Cost {r._2}; case-miles {r._3} million; on 2-day lanes {r._4}; P1 share {r._5}", "RECORDED", "Equal cost with fewer miles shows flat-cost routes were arbitrary, which led to truck cost per case.", "results/lp/route_ties.csv")

    # Task 3.
    dual = root / "results" / "duality"
    for r in pd.read_csv(dual / "verification.csv").itertuples():
        group = next((k for k in DUAL_GUIDE if r.check.startswith(k)), "")
        log.add("T3", "Primal-dual verification", r.check, "Full base LP. HiGHS duals, plus the hand-derived dual LP solved separately. Tolerance 1e-5.", r.check, r.detail, passfail(r.passed), DUAL_GUIDE.get(group, ""), "results/duality/verification.csv")
    terms = pd.read_csv(dual / "terms.csv")
    objective = float(comparison[comparison["Case"] == "base"]["Total cost"].iloc[0])
    log.add("T3", "Primal-dual verification", "Dual objective terms sum to the primal cost", "Terms by constraint family, from HiGHS duals.", f"{objective:,.2f}", f"{terms['CU'].sum():,.4f}", passfail(abs(terms["CU"].sum() - objective) < 0.01), "The cost can be fully explained by resource values.", "results/duality/terms.csv")
    for r in pd.read_csv(dual / "degeneracy.csv").itertuples():
        log.add("T3", "Uniqueness", r.measure, "Final HiGHS simplex basis, base LP.", "Measurement", r.count, "RECORDED", "Zero-valued basic variables mean some duals may not be unique; zero reduced costs would mean other optimal plans.", "results/duality/degeneracy.csv")
    for r in pd.read_csv(dual / "uniqueness.csv").itertuples():
        log.add("T3", "Uniqueness", f"HiGHS vs. separately solved dual: {r.Dual}", "Same LP, two dual solutions.", "Measurement", f"{r._3} of {r.Rows} rows differ; largest difference {r._4:.4f} CU", "RECORDED", "Zero differences mean those prices can be quoted as single numbers." if r._3 == 0 else "Some values aren't unique. See the kink checks.", "results/duality/uniqueness.csv")
    for r in pd.read_csv(dual / "kinks.csv").itertuples():
        log.add("T3", "Case-value kinks", f"{r.Node} {r.Family} day {r.Day}", "Requirement moved 0.001 cases each way and re-solved.", "Both dual values lie within the two measured slopes", f"HiGHS {r._4:.3f}; dual LP {r._5:.3f}; slope with one less {r._6:.3f}; with one more {r._7:.3f}", passfail(r._8), "A genuine kink: both values are valid, so don't quote one number.", "results/duality/kinks.csv")
    for r in pd.read_csv(dual / "shadow_price_checks.csv").itertuples():
        step = "0.01 hours" if r.symbol == "mu" else "1 case"
        log.add("T3", "Shadow prices vs. re-solves", f"{r.symbol} at {r.key}", f"Limit moved {step} each way and re-solved.", "Predicted slope lies between the measured slopes", f"Price {r.shadow_price:.3f}; predicted {r.predicted_dZ_dLimit:.3f}; measured {r.measured_left_slope:.3f} and {r.measured_right_slope:.3f}", passfail(r.matches), "The solver's shadow price matches the real change in cost.", "results/duality/shadow_price_checks.csv")
    for r in pd.read_csv(dual / "shadow_summary.csv").itertuples():
        log.add("T3", "Shadow price summary", r.Constraint, "Base LP, HiGHS duals.", "Measurement", f"{r.Rows} rows; {r.Binding} binding; {r._4} priced; largest {r._5:.2f}; sum {r._6:.2f} {r.Unit}", "RECORDED", r.Meaning, "results/duality/shadow_summary.csv")
    for r in pd.read_csv(dual / "causes.csv").itertuples():
        log.add("T3", "Bottleneck causes", r.Case, "Re-solve with this one change.", "Measurement", f"Cost {r._2:,.2f}; priced capacity rows {r._3}; sum of prices {r._4:.2f}; where: {r.Where}", "RECORDED", "Shows whether capacity is priced because of the plant, or of a rule or cost assumption.", "results/duality/causes.csv")
    for r in pd.read_csv(dual / "local_vs_resolve.csv").itertuples():
        inside = not str(r.Point).startswith("Beyond")
        error = r._7
        obtained = f"Value {r.Value:,.3f}; predicted {r._5:,.3f}; re-solved {r._6:,.3f}; error {error:,.4f}"
        if inside:
            log.add("T3", "Local ranges vs. re-solves", f"{r.Item}: {r.Point}", f"{r.Kind}. HiGHS range {r.Range}.", "Prediction exact inside the range", obtained, passfail(abs(error) < 1e-3), "Inside the range, the local result is exact.", "results/duality/local_vs_resolve.csv")
        else:
            log.add("T3", "Local ranges vs. re-solves", f"{r.Item}: {r.Point}", f"{r.Kind}. HiGHS range {r.Range}.", "No promise beyond the range", obtained, "RECORDED", "Beyond the range, a re-solve is needed.", "results/duality/local_vs_resolve.csv")
    for r in pd.read_csv(dual / "envelope_check.csv").itertuples():
        log.add("T3", "Envelope theorem", f"{r.Plant}: dZ/dH across all days", f"Base hours {r._2:.4f}; moved 0.001 hours per day each way.", f"Slope {r._4:.3f}, minus the sum of shadow prices", f"Measured {r._5:.3f} and {r._6:.3f}", passfail(abs(r._5 - r._4) < 0.01 and abs(r._6 - r._4) < 0.01), "The cost curve's slope equals minus the shadow prices.", "results/duality/envelope_check.csv")
    for r in pd.read_csv(dual / "sensitivity_experiments.csv").itertuples():
        if r.status == "optimal":
            obtained = f"Cost {r.total_cost:,.2f} ({r.change_pct:+.2f}%); prediction error {r.first_order_error_pct:+.2f}%; lost {r.lost_cases:,.0f}; lowest fill {r.lowest_fill * 100:.1f}%; overtime {r.overtime_hours:.1f} h; production moved {r.production_plan_changed * 100:.0f}%; shipments moved {r.shipment_plan_changed * 100:.0f}%"
            meaning = "Full re-solve. The prediction error shows how far the base duals remain useful."
        else:
            obtained, meaning = f"Status {r.status}", "No plan exists under this change."
        log.add("T3", f"Sensitivity: {r.label}", f"Multiplier {r.factor:g}", f"{r.label} x {r.factor:g}; everything else at base.", "Measurement", obtained, "RECORDED", meaning, "results/duality/sensitivity_experiments.csv")
    for r in pd.read_csv(dual / "opening_stock.csv").itertuples():
        log.add("T3", "Opening stock test", f"DC stock x {r._1:g}", "Only DC opening stock changes.", "Measurement", f"Cost {r._3:,.2f} ({r._4:+.2f}%)", "RECORDED", "Tests whether negative case values mean excess opening stock.", "results/duality/opening_stock.csv")

    # Task 4.
    simplex = root / "results" / "simplex"
    for r in pd.read_csv(simplex / "known_answers.csv").itertuples():
        log.add("T4", "Hand-calculated examples", r.Example, f"Layer 1 example through the from-scratch simplex. Phase I {r._4} pivots; Phase II {r._5} pivots.", r._2, r._3, passfail(r.Match == "Yes"), "The simplex agrees with the worked answer.", "results/simplex/known_answers.csv")
    bench = pd.read_csv(simplex / "benchmark.csv")
    for r in bench.itertuples():
        pivots = "" if pd.isna(r.Iterations) else f"; {int(r.Iterations)} pivots"
        log.add("T4", "Benchmark", f"{r.Case}: {r.Solver}", f"{r.Description}. {r.Rows} rows, {r.Variables} variables.", "Measurement", f"Status {r.Status}; objective {r.Objective:,.6f}{pivots}; {r._11:.4f} s", "RECORDED", "Times are for the solve only, and vary between runs.", "results/simplex/benchmark.csv")
    for r in pd.read_csv(simplex / "comparison.csv").itertuples():
        log.add("T4", "Solver agreement", f"{r.Case}: Python vs. {r.Reference}", "Same LP matrices.", "Objectives agree within 1e-6 and no variable differs by more than 1e-6", f"Objective difference {r._3:.2e}; largest variable difference {r._4:.2e}; variables that differ {r._5}", passfail(r._3 < 1e-6 * max(1.0, objective) and r._5 == 0), "Separate implementations reach the same plan.", "results/simplex/comparison.csv")
    for r in pd.read_csv(simplex / "verification.csv").itertuples():
        log.add("T4", "Optimality checks", f"{r.Case}: {r.check}", "Recalculated from the LP's data and the reported solution.", "Within tolerance", f"{r.value:.2e}", passfail(r.passed), "The answer meets the conditions for optimality.", "results/simplex/verification.csv")

    # Fill-rate diagnostic.
    fill = root / "results" / "fill_rate_diagnostic"
    if (fill / "7_experiments.csv").exists():
        for r in pd.read_csv(fill / "1_market_fill.csv").itertuples():
            log.add("FR", "Achieved fill rates", r.Market, "Base LP. Required fill 95%.", "Measurement", f"Demand {r._2:,.2f}; lost {r._3:,.2f}; achieved {r._4 * 100:.2f}%; slack {r._6:.2f} points; unused allowance {r._8:,.2f} cases", "RECORDED", "Slack above zero means the constraint isn't limiting this market.", "results/fill_rate_diagnostic/1_market_fill.csv")
        for r in pd.read_csv(fill / "2_constraint_checks.csv").itertuples():
            log.add("FR", "Constraint verification", f"{r.Market}: {r.Check}", "Read from the model's own row and from the solution tables.", r.Expected, r.Obtained, passfail(r.Passed), "The constraint and its quantities are built correctly.", "results/fill_rate_diagnostic/2_constraint_checks.csv")
        for r in pd.read_csv(fill / "7_experiments.csv").itertuples():
            if r.Status == "optimal":
                obtained = f"Cost {r._5:,.2f} ({r._6:+.2f}%); lowest fill {r._7 * 100:.2f}%; lost {r._9:,.1f}; production {r._10:,.1f}; average stock {r._14:,.1f}; overtime {r._13:.2f} h; fill price sum {r._17:.2f}"
            else:
                obtained = f"Status {r.Status}: no plan returned"
            log.add("FR", f"Experiments: {r.Kind}", r.Experiment, f"One change from the base case. {r.Note if isinstance(r.Note, str) else ''}", "Measurement", obtained, "RECORDED", "Compared with the base case to isolate this change's effect.", "results/fill_rate_diagnostic/7_experiments.csv")
        for r in pd.read_csv(fill / "9_cases_that_did_not_solve.csv").itertuples():
            log.add("FR", "Cases that didn't solve", r.Experiment, "Fill constraint removed. Fewest cases the network can lose, and each market's best fill with absolute priority.", "A proven reason why it didn't solve", f"Reported {r._2}; HiGHS {r._3}; relaxed model {r._4}; fewest lost {r._5:,.1f} vs. {r._6:,.1f} allowed; lowest best-possible fill {r._7 * 100:.2f}% at {r._8}. {r.Conclusion}", passfail(r.Conclusion.startswith("Proven") or r.Conclusion.startswith("Infeasible even")), "Explains the case, so it isn't left as an unknown.", "results/fill_rate_diagnostic/9_cases_that_did_not_solve.csv")
        for r in pd.read_csv(fill / "8_penalty_thresholds.csv").itertuples():
            log.add("FR", "Thresholds", r.Event, "Bisection with full re-solves.", "Measurement", f"{r._2}. {r.Note}", "RECORDED", "Shows how far values must move before the fill rate is affected.", "results/fill_rate_diagnostic/8_penalty_thresholds.csv")

    # Task 5: Layer 4 lot-sizing MILP.
    milp = root / config["milp"]["results_dir"]
    if (milp / "comparison_all_cases.csv").exists():
        for r in pd.read_csv(milp / "hand_examples.csv").itertuples():
            log.add("T5", "Hand-calculated examples", r.Example, r.Working, f"{r._2:,.2f} CU; {r._4} setups or changeovers", f"{r._3:,.2f} CU; {r._5} setups or changeovers", passfail(r.Match == "Yes"), "The model matches a worked answer.", "results/milp/hand_examples.csv")
        for r in pd.read_csv(milp / "logic_table.csv").to_dict("records"):
            log.add("T5", "One-day logic table", f"Start {r['start']}; A to B {r['A to B']}; B to A {r['B to A']}; end A {r['end on A']}, end B {r['end on B']}", "Every combination fixed in the real 4b model, one day.", f"{r['Physical rule']}; make A {r['rule: make A']}; make B {r['rule: make B']}", f"{r['Model']}; make A {r['model: make A']}; make B {r['model: make B']}", passfail(r["Match"] == "Yes"), "The constraints allow exactly what a real line can do.", "results/milp/logic_table.csv")
        for r in pd.read_csv(milp / "enumeration.csv").itertuples():
            log.add("T5", "Exhaustive enumeration", f"{r.Instance}: {r.Model}", f"One LP for each of {r._5} possible schedules, with no binaries and no flow constraint.", f"{r._4:,.4f} CU", f"{r._3:,.4f} CU", passfail(r.Match == "Yes"), "The solver found the true best schedule, proved by trying them all.", "results/milp/enumeration.csv")
        for r in pd.read_csv(milp / "block_off_check.csv").itertuples():
            log.add("T5", "Switching the block off", r.Case, "Base data with the block's costs and times at zero.", f"LP objective {r._2:,.4f}, within {r.Allowed:,.2f}", f"{r._3:,.4f}; difference {r.Difference:,.4f}", passfail(r.Match == "Yes"), "With nothing to pay, the MILP gives back the validated LP.", "results/milp/block_off_check.csv")
        for r in pd.read_csv(milp / "fixed_binary_check.csv").itertuples():
            log.add("T5", "Fixed-decision re-solve", r.Model, "All binaries fixed at the plan's values, then re-solved.", f"At most the MILP objective {r._2:,.4f}, within the gap", f"{r._3:,.4f}; difference {r.Difference:,.4f}", passfail(r.Match == "Yes"), "The continuous part of the plan is optimal for its setup decisions.", "results/milp/fixed_binary_check.csv")
        for r in pd.read_csv(milp / "checks_all.csv").itertuples():
            log.add("T5", f"Plan checks: {r.group}", f"{r.case}, {r.model}: {r.check}", "Separate arithmetic from the plan's tables, including a walk of each line from its initial setup.", "Check holds", r.detail if isinstance(r.detail, str) else "Holds", passfail(r.passed), "The plan is physically possible and correctly costed.", "results/milp/checks_all.csv")
        for r in pd.read_csv(milp / "comparison_all_cases.csv").itertuples():
            log.add("T5", "Model comparison", f"{r.Case}: {r.Model}", f"Status {r.status}; relative gap target {config['milp']['mip_gap']}.", "Measurement", f"Cost {r.objective:,.2f}; setups {r.paid_setups}; changeovers {r.changeovers}; utilization {r.line_utilization * 100:.1f}%; overtime {r.overtime_hours:.2f} h; average stock {r.average_stock_cases:,.0f}; gap {r.gap}; bound {r.best_bound}; nodes {r.nodes}; {r.seconds:.2f} s", "RECORDED", "See docs/milp_formulation.md for the reading of these figures.", "results/milp/comparison_all_cases.csv")
        bigm = pd.read_csv(milp / "bigm_comparison.csv")
        for r in bigm.to_dict("records"):
            log.add("T5", "Tight bounds change nothing but the proof", f"{r['Model']}: {r['M']}: tight optimum lies in the proven interval", "Same data and solver settings. A weak formulation may stop early.", "Proven bound <= tight optimum <= plan cost", f"Bound {r['Proven bound']:,.2f}; plan {r['Objective']:,.2f}; status {r['Status']}", passfail(r["Tight optimum inside proven interval"] == "Yes"), "Tightening removes no optimal plan.", "results/milp/bigm_comparison.csv")
            log.add("T5", "Tight bounds: measurements", f"{r['Model']}: {r['M']}", "Same data and solver settings.", "Measurement", f"Gap at stop {r['Gap at stop']:.2e}; root relaxation {r['Root relaxation']:,.2f}; root gap {r['Root gap'] * 100:.2f}%; nodes {r['Nodes']}; {r['Seconds']:.2f} s", "RECORDED", "A higher root relaxation means the formulation proves more before branching.", "results/milp/bigm_comparison.csv")
        for r in pd.read_csv(milp / "changeover_cost_sweep.csv").itertuples():
            log.add("T5", "Changeover cost sweep", f"Multiplier {r._1:g}", "4b, base data. Changeover time unchanged.", "Measurement", f"Changeovers {r.Changeovers}; total {r._9:,.2f}; transport {r._6:,.2f}; holding {r._7:,.2f}; gap {r.Gap}", "RECORDED", "Shows how costly a changeover must be before a plant stays dedicated.", "results/milp/changeover_cost_sweep.csv")
        for r in pd.read_csv(milp / "starting_setup_sensitivity.csv").to_dict("records"):
            log.add("T5", "Starting setups and final state", f"{r['Data']}: {r['Case']}", "4b. Provisional assumption R10 and default D4 varied, one at a time.", "Measurement", f"Changeovers {r['Changeovers']}; total {r['Total cost']:,.2f}; transport {r['Transport cost']:,.2f}; P1 makes {r['P1 F1']:,.0f} F1 and {r['P1 F2']:,.0f} F2; P2 makes {r['P2 F1']:,.0f} F1 and {r['P2 F2']:,.0f} F2; status {r['Status']}", "RECORDED", "Shows how far the plan depends on an assumed starting state.", "results/milp/starting_setup_sensitivity.csv")
        for r in pd.read_csv(milp / "model_size_and_runtime.csv").to_dict("records"):
            log.add("T5", "Repeatability", f"{r['Model']}: same objective on every repeat", f"{r['Repeats']} repeats, fixed threads.", "Spread at most 1e-6 CU", f"Spread {r['Objective spread across repeats']:.2e}; median {r['Median seconds']:.2f} s", passfail(r["Same objective every time"] == "Yes"), "Results don't depend on solver timing.", "results/milp/model_size_and_runtime.csv")
        for r in pd.read_csv(milp / "lp_plan_charged.csv").itertuples():
            log.add("T5", "LP plan when setups are charged", r.Model, "LP production fixed; only setup decisions and flows re-solved.", "Measurement", f"Status {r.Status}; cost {r._3}; own plan {r._8:,.2f}; saving {r._9}", "RECORDED", "The cost of planning without the setup block, then implementing the plan.", "results/milp/lp_plan_charged.csv")

    # Week 5: siloed baseline.
    base_dir = root / config["baseline"]["results_dir"]
    if (base_dir / "comparison.csv").exists():
        for r in pd.read_csv(base_dir / "hand_trace.csv").to_dict("records"):
            log.add("W5", "Hand-checked trace", f"Day {r['Day']}", "One plant, DC and market; 5 days; worked by hand before the code ran (src/northstar/baseline/examples.py).", f"Stock M, D, P {r['Hand: M, D, P stock']}; made, P-D, D-M {r['Hand: made, P-D, D-M']}", f"Stock {r['Simulated']}; flows {r['Simulated ']}", passfail(r["Match"] == "Yes"), "The simulation follows the rules exactly as written.", "results/baseline/hand_trace.csv")
        for r in pd.read_csv(base_dir / "checks_all.csv").to_dict("records"):
            outcome = r["kind"] == "outcome of the rules"
            log.add("W5", f"Plan checks: {r['group']}", f"{r['case']}: {r['check']}", "Same validators as the LP and MILP, with no model equations." + (" An outcome of the rules, so reported rather than required." if outcome else ""), "Measurement" if outcome else "Check holds", r["detail"] if isinstance(r["detail"], str) else "Holds", "RECORDED" if outcome else passfail(r["passed"]), "Whether the rules happen to meet this target." if outcome else "The simulated plan is physically possible and correctly costed.", "results/baseline/checks_all.csv")
        for r in pd.read_csv(base_dir / "comparison.csv").to_dict("records"):
            log.add("W5", "Baseline against the optimized plans", r["Case"], "Per-case basis is exactly the 4b objective. Provisional until Week 9.", "Measurement", f"Per-case {r['Per-case cost']:,.2f}; whole-truck {r['Whole-truck cost']:,.2f}; LP {r['LP']:,.2f}; 4b {r['4b MILP']:,.2f}; changeovers {r['changeovers']}; lowest fill {r['Lowest market fill'] * 100:.2f}%; ending shortfall {r['Ending shortfall vs targets (cases)']:,.1f} cases", "RECORDED", "Not a savings claim: the comparison is provisional.", "results/baseline/comparison.csv")
            if r["Ending shortfall vs targets (cases)"] <= 1e-6 and r["Lowest market fill"] >= 0.95 - 1e-9:
                log.add("W5", "Baseline cost can't beat the optimum", r["Case"], "The baseline plan meets every 4b constraint, so 4b's optimum must cost no more.", f"4b {r['4b MILP']:,.2f} <= baseline", f"Baseline {r['Per-case cost']:,.2f}", passfail(r["4b MILP"] <= r["Per-case cost"] + 1e-3), "A cheaper feasible baseline would expose an error in 4b.", "results/baseline/comparison.csv")
        for r in pd.read_csv(base_dir / "closing_value.csv").to_dict("records"):
            log.add("W5", "Closing-stock value", f"{r['Case']}: {r['Plan']}", "Day 21 stock valued at the cheapest cost to make and move it to where it sits (M14). Reporting only.", "Measurement", f"Operating {r['Operating cost']:,.2f}; closing value {r['Closing stock value']:,.2f}; net {r['Net cost']:,.2f}; above targets {r.get('Stock above last-day targets (cases)', r.get('Stock above day 21 targets (cases)')):,.1f}; service gap {r['Ending service gap (cases)']:,.1f}", "RECORDED", "Shows how much of each plan's cost is stock it still owns.", "results/baseline/closing_value.csv")
            if r["Plan"] != "Siloed baseline":
                log.add("W5", "Optimized plans meet every day 21 target", f"{r['Case']}: {r['Plan']}", "Ending targets are a constraint in the LP and 4b.", "Service gap 0 cases", f"{r['Ending service gap (cases)']:.6f} cases", passfail(r["Ending service gap (cases)"] <= 1e-4), "The closing-value calculation reads the same targets the models enforce.", "results/baseline/closing_value.csv")
        for r in pd.read_csv(base_dir / "order_size_sensitivity.csv").to_dict("records"):
            log.add("W5", "Order size sensitivity", f"{r['Order size (days of mean demand)']:g} days", "Base data; markets and DCs both changed.", "Measurement", f"Per-case {r['Per-case cost']:,.2f}; holding {r['Holding']:,.2f}; changeovers {r['Changeovers']}; lowest fill {r['Lowest market fill'] * 100:.2f}%", "RECORDED", "Shows how much the result depends on default W3.", "results/baseline/order_size_sensitivity.csv")

    # Task 6: Layer 5 integrated MILP. Plans are solved by run_integrated.py --solve and re-checked here.
    integ = root / config["integrated"]["results_dir"]
    if (integ / "comparison.csv").exists():
        for r in pd.read_csv(integ / "hand_examples.csv").to_dict("records"):
            log.add("T6", "Hand-calculated examples", r["Example"], r["Working"], f"{r['Hand answer']:,.2f}", f"{r['Solver answer']:,.2f}", passfail(r["Match"] == "Yes"), "The model matches a worked answer.", "results/integrated/hand_examples.csv")
        for r in pd.read_csv(integ / "checks_all.csv").to_dict("records"):
            log.add("T6", f"Plan checks: {r['group']}", f"{r['plan']}: {r['check']}", "Saved plan rebuilt and checked with separate arithmetic, no model equations.", "Check holds", r["detail"] if isinstance(r["detail"], str) else "Holds", passfail(r["passed"]), "The plan is physically possible and correctly costed.", "results/integrated/checks_all.csv")
        for r in pd.read_csv(integ / "solver_performance.csv").to_dict("records"):
            log.add("T6", "Solver performance", r["Plan"], "HiGHS, fixed threads, node limit; gap target 0.1%.", "Measurement", f"Status {r['Status']}; objective {r['Objective']:,.2f}; bound {r['Proven bound']:,.2f}; gap {r['Gap']:.2%}; {r['Nodes']} nodes; {r['Seconds']:,.1f} s", "RECORDED", "A stopped plan is reported with its proven gap, never as optimal.", "results/integrated/solver_performance.csv")
        for r in pd.read_csv(integ / "comparison.csv").to_dict("records"):
            log.add("T6", "Plan comparison", r["Plan"], f"Accounting: {r['Accounting']}.", "Measurement", f"Cost {r['objective']:,.2f}", "RECORDED", "See docs/integrated_formulation.md for the reading.", "results/integrated/comparison.csv")

    # Additional Task 1: late delivery and customer churn.
    late_dir = root / config["late_delivery"]["results_dir"]
    if (late_dir / "base_case.csv").exists():
        for r in pd.read_csv(late_dir / "regression.csv").to_dict("records"):
            if r["Same"] in ("Yes", "NO"):
                log.add("AT1", "Regression", f"{r['Model']} with late delivery switched off", "Same data and settings as before Additional Task 1.", f"{r['Existing objective']:,.4f}", f"{r['Late delivery switched off']:,.4f}", passfail(r["Same"] == "Yes"), "Adding the option changed nothing when it is off.", "results/late_delivery/regression.csv")
        for r in pd.read_csv(late_dir / "checks_all.csv").to_dict("records"):
            log.add("AT1", f"Plan checks: {r['group']}", f"{r['plan']}: {r['check']}", "Separate arithmetic from the plan's tables, including demand split, no early delivery, grace period, market stock and backlog shipments.", "Check holds", r["detail"] if isinstance(r["detail"], str) else "Holds", passfail(r["passed"]), "The plan accounts for every unit of demand once, physically.", "results/late_delivery/checks_all.csv")
        for r in pd.read_csv(late_dir / "cost_reconciliation.csv").to_dict("records"):
            log.add("AT1", "Cost reconciliation", r["Plan"], "Cost groups, including late delivery, churn and lost sales, summed.", f"Objective {r['Objective']:,.4f}", f"Parts sum {r['Cost parts sum']:,.4f}", passfail(bool(r["Reconciles"])), "No cost part is left out of the total.", "results/late_delivery/cost_reconciliation.csv")
        for r in pd.read_csv(late_dir / "base_case.csv").to_dict("records"):
            log.add("AT1", "Base case with late delivery", r["Plan"], "Penalties 0/2/4/7; churn 0/2/5/12%; CLV 4 x margin (synthetic).", "Measurement", f"Objective {r['Total objective']:,.2f}; on-time fill {r['On-time fill rate'] * 100:.2f}%; eventual fill {r['Eventual fill rate'] * 100:.2f}%; late {r['Late cases']:,.1f}; lost {r['Lost']:,.1f}; late cost {r['Total late-delivery penalty']:,.2f}; churn {r['Total expected churn cost']:,.2f}", "RECORDED", "See docs/late_delivery.md.", "results/late_delivery/base_case.csv")
        for r in pd.read_csv(late_dir / "sensitivity_4b.csv").to_dict("records"):
            log.add("AT1", "Sensitivity on 4b", r["Case"], "One change from the base settings.", "Measurement", f"Objective {r['Total objective']:,.2f}; late {r['Late cases']:,.1f}; lost {r['Lost cases']:,.1f}; late cost {r['Late-delivery cost']:,.2f}; churn {r['Expected churn cost']:,.2f}", "RECORDED", "Shows when late delivery is worth it.", "results/late_delivery/sensitivity_4b.csv")

    # Task 7: two-stage stochastic optimization.
    stoch = root / config["stochastic"]["results_dir"]
    if (stoch / "checks_all.csv").exists():
        for r in pd.read_csv(stoch / "checks_all.csv").to_dict("records"):
            log.add("T7", f"Checks: {r['group']}", r["check"], "Separate arithmetic: scenarios, hand examples, feasibility, and every saved scenario plan.", "Check holds", r["detail"] if isinstance(r["detail"], str) else "Holds", passfail(r["passed"]), "See docs/stochastic_formulation.md, section 8.", "results/stochastic/checks_all.csv")
        if (stoch / "values.csv").exists():
            for r in pd.read_csv(stoch / "values.csv").to_dict("records"):
                log.add("T7", "Stochastic values", r["Measure"], "SP, EV, EEV, WS, VSS and EVPI with proven ranges.", "Measurement", f"{r['Value']:,.4f}", "RECORDED", "VSS = EEV - SP; EVPI = SP - WS.", "results/stochastic/values.csv")
        if (stoch / "solver.csv").exists():
            for r in pd.read_csv(stoch / "solver.csv").to_dict("records"):
                log.add("T7", "Solver performance", r["Problem"], "Solver and machine as recorded in the file.", "Measurement", f"Expected cost {r['Expected cost']:,.2f}; lower bound {r['Lower bound']:,.2f}; status {r['Status']}", "RECORDED", "Stopped solves are reported with proven ranges.", "results/stochastic/solver.csv")

    # Task 8: CVaR.
    cvar_dir = root / config["cvar"]["results_dir"]
    if (cvar_dir / "checks_all.csv").exists():
        for r in pd.read_csv(cvar_dir / "checks_all.csv").to_dict("records"):
            log.add("T8", f"Checks: {r['group']}", r["check"], "Hand example, CVaR arithmetic by independent methods, and every saved candidate plan.", "Check holds", r["detail"] if isinstance(r["detail"], str) else "Holds", passfail(r["passed"]), "See docs/cvar_formulation.md, section 4.", "results/cvar/checks_all.csv")
        if (cvar_dir / "cvar_results.csv").exists():
            for r in pd.read_csv(cvar_dir / "cvar_results.csv").to_dict("records"):
                log.add("T8", "Risk-averse plan", f"lambda {r['Lambda']:g}", "Best candidate for expected cost + lambda x CVaR95.", "Measurement", f"{r['Chosen plan']}; expected {r['Expected cost']:,.2f}; CVaR95 {r['CVaR 95%']:,.2f}; worst {r['Worst scenario cost']:,.2f}; gap {r['Gap']:.2%}", "RECORDED", "See docs/cvar_formulation.md.", "results/cvar/cvar_results.csv")

    # Task 9: rolling horizon.
    roll_dir = root / config["rolling"]["results_dir"]
    if (roll_dir / "checks_all.csv").exists():
        for r in pd.read_csv(roll_dir / "checks_all.csv").to_dict("records"):
            log.add("T9", f"Checks: {r['group']}", r["check"], "Experiment definitions, baseline regression, and the accounts of every saved policy run.", "Check holds", r["detail"] if isinstance(r["detail"], str) else "Holds", passfail(r["passed"]), "See docs/rolling_horizon.md.", "results/rolling/checks_all.csv")
        if (roll_dir / "summary.csv").exists():
            for r in pd.read_csv(roll_dir / "summary.csv").to_dict("records"):
                log.add("T9", "Policy result", f"{r['Experiment']} / {r['Policy']}", "Same realized demand and outages for every policy.", "Measurement", f"cost {r['Total realized cost']:,.2f}; fill {r['Fill rate (eventual)']:.2%}; lost {r['Lost sales (cases)']:,.1f}", "RECORDED", "See docs/rolling_horizon.md.", "results/rolling/summary.csv")

    # Task 10: dynamic programming and scalability.
    dp_dir = root / "results" / "dp"
    if (dp_dir / "checks_all.csv").exists():
        for r in pd.read_csv(dp_dir / "checks_all.csv").to_dict("records"):
            log.add("T10", f"DP: {r['group']}", r["check"], "Single DC (D2, F1); deterministic and stochastic demand.", "Check holds", r["detail"] if isinstance(r["detail"], str) else "Holds", passfail(r["passed"]), "See docs/dynamic_programming.md.", "results/dp/checks_all.csv")
    scal = root / "results" / "scalability" / "scalability.csv"
    if scal.exists():
        for r in pd.read_csv(scal).to_dict("records"):
            log.add("T10", "Scalability", r["Instance"], f"{r['Engine']}, {r['Time limit (s)']:.0f} s limit.", "Measurement", f"{r['Variables']} variables, {r['Constraints']} constraints, {r['Status']}, gap {r['Gap']}, {r['Solve seconds']} s, {r['Peak memory (MB)']} MB", "RECORDED", "See docs/scalability.md.", "results/scalability/scalability.csv")

    # The 14-day case.
    for sub, what, doc in (("", "Tasks 1-2", "docs/decisions.md (H1-H4)"), ("rolling", "Task 9", "docs/decisions.md (H5-H6)")):
        f = root / "results" / "h14" / sub / "checks_all.csv"
        if f.exists():
            rel = f.relative_to(root).as_posix()
            for r in pd.read_csv(f).to_dict("records"):
                log.add("H14", f"{what}: {r['group']}", r["check"], "14-day horizon, defaults H1-H6 (provisional).", "Check holds", r["detail"] if isinstance(r["detail"], str) else "Holds", passfail(r["passed"]), f"See {doc}.", rel)
    h14_roll = root / "results" / "h14" / "rolling" / "summary.csv"
    if h14_roll.exists():
        for r in pd.read_csv(h14_roll).to_dict("records"):
            log.add("H14", "Task 9: policy result", f"{r['Experiment']} / {r['Policy']}", "14 days; same realized demand and outages for every policy.", "Measurement", f"cost {r['Total realized cost']:,.2f}; fill {r['Fill rate (eventual)']:.2%}; lost {r['Lost sales (cases)']:,.1f}", "RECORDED", "See docs/decisions.md (H5-H6).", "results/h14/rolling/summary.csv")

    # Excel.
    excel_file = root / "excel" / "verification_results.csv"
    conditions = {
        "Workbook passes all its own checks": "Workbook recalculated in real Excel with the HiGHS plan.",
        "Excel total cost equals the HiGHS objective": "Cost!B10 compared with the Python objective. Tolerance 0.01.",
        "No formula errors": "All model sheets scanned for formula errors.",
        "Dual objective terms equal the live primal cost": "Duality sheet's sum compared with Cost!B10.",
        "Adding 500 cases of production makes the checks fail": "P1 F1 day 4 production raised by 500, without saving.",
        "Changing C to 1.5 flows through to line hours": "Inputs!B4 set to 1.5, without saving.",
        "Restoring the values returns to all checks passing": "Changed cells restored.",
    }
    meanings = {
        "Workbook passes all its own checks": "Excel's separately written formulas accept the plan.",
        "Excel total cost equals the HiGHS objective": "Python and Excel agree on the plan's cost.",
        "No formula errors": "The workbook calculates cleanly.",
        "Dual objective terms equal the live primal cost": "Strong duality holds in the workbook too.",
        "Adding 500 cases of production makes the checks fail": "The checks are real: they catch a broken plan.",
        "Changing C to 1.5 flows through to line hours": "Inputs really drive the model.",
        "Restoring the values returns to all checks passing": "The test left the model unchanged.",
    }
    if excel_file.exists():
        for r in pd.read_csv(excel_file, encoding="utf-8-sig").itertuples():
            key = "Solver" if "Solver" in r.test else r.test
            log.add("EX", "Workbook tests in real Excel", r.test, conditions.get(key, "Hand_Example sheet (E1), Simplex LP engine, started from zero."), "Test's condition holds", r.detail, r.result if r.result in ("PASS", "FAIL", "NOT RUN") else "FAIL", meanings.get(key, "Excel's own Solver reaches the worked answer of 1,120."), "tools/verify_excel.ps1")

    return objective


def add_unit_tests(root, log, unit_json):
    catalog = load_catalog(root)
    with open(unit_json, encoding="utf-8") as handle:
        records = json.load(handle)
    for r in records:
        name = short_name(r["id"])
        conditions, expected, meaning = catalog.get(name, ["Not in the catalog", "Not in the catalog", "Not in the catalog"])
        values = "; ".join(r["values"]) or "No values recorded"
        if r["value_count"] > len(r["values"]):
            values += f"; plus {r['value_count'] - len(r['values'])} further assertions"
        obtained = f"{values}. {r['seconds']:.3f} s."
        if r["message"]:
            obtained = f"{r['message']} {obtained}"
        section = r["id"].split(".")[-3] + ": " + r["id"].split(".")[-2]
        log.add("UT", section, name, conditions, expected, obtained, r["outcome"] if r["outcome"] in ("PASS", "FAIL") else "FAIL", meaning, r["id"])


# ---- Writing the log ------------------------------------------------------------------------

def _cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ")


def summarize(records):
    frame = pd.DataFrame(records, columns=FIELDS)
    rows = []
    for stage in dict.fromkeys(frame["stage"]):
        part = frame[frame["stage"] == stage]
        counts = part["result"].value_counts()
        rows.append({"Stage": stage, "Records": len(part), "PASS": int(counts.get("PASS", 0)), "FAIL": int(counts.get("FAIL", 0)), "RECORDED": int(counts.get("RECORDED", 0)), "NOT RUN": int(counts.get("NOT RUN", 0))})
    summary = pd.DataFrame(rows)
    return summary


def write_run(folder, run_id, records, environment):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(records, columns=FIELDS)
    frame.to_csv(folder / "test_log.csv", index=False, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
    summary = summarize(records)
    summary.to_csv(folder / "summary.csv", index=False, lineterminator="\n")
    with open(folder / "environment.json", "w", encoding="utf-8", newline="\n") as handle:
        json.dump(environment, handle, indent=2)
    total_fail = int(summary["FAIL"].sum())
    lines = [
        f"# Test log: run {run_id}", "",
        f"**Overall: {'ALL CHECKS PASSED' if total_fail == 0 else f'{total_fail} CHECKS FAILED'}.** {int(summary['PASS'].sum())} passed, {total_fail} failed, {int(summary['RECORDED'].sum())} measurements recorded, {int(summary['NOT RUN'].sum())} not run.", "",
        "**PASS or FAIL** means the test has a pass rule. **RECORDED** is a measurement or experiment with no pass rule. A pass shows the stated condition held under the stated conditions; it doesn't show that assumed values are realistic. See `docs/assumptions.md`.", "",
        "## Conditions of this run", "", "| Item | Value |", "|---|---|",
    ]
    for key, value in environment.items():
        lines.append(f"| {key} | {_cell(value)} |")
    lines += ["", "## Summary", "", "| Stage | Records | PASS | FAIL | RECORDED | NOT RUN |", "|---|---:|---:|---:|---:|---:|"]
    lines += [f"| {r.Stage} | {r.Records} | {r.PASS} | {r.FAIL} | {r.RECORDED} | {r._6} |" for r in summary.itertuples()]
    failures = frame[frame["result"].isin(["FAIL", "NOT RUN"])]
    if not failures.empty:
        lines += ["", "## Failed or not run", "", "| ID | Test | Obtained | Result |", "|---|---|---|---|"]
        lines += [f"| {r.test_id} | {_cell(r.test)} | {_cell(r.obtained)} | {r.result} |" for r in failures.itertuples()]
    for stage in dict.fromkeys(frame["stage"]):
        lines += ["", f"## {stage}"]
        for section in dict.fromkeys(frame[frame["stage"] == stage]["section"]):
            part = frame[(frame["stage"] == stage) & (frame["section"] == section)]
            lines += ["", f"### {section}", "", "| ID | Test | Conditions | Expected | Obtained | Result | Interpretation | Evidence |", "|---|---|---|---|---|---|---|---|"]
            lines += [f"| {r.test_id} | {_cell(r.test)} | {_cell(r.conditions)} | {_cell(r.expected)} | {_cell(r.obtained)} | {r.result} | {_cell(r.interpretation)} | {_cell(r.evidence)} |" for r in part.itertuples()]
    (folder / "test_log.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return total_fail


def append_history(path, row):
    path = Path(path)
    frame = pd.DataFrame([row])
    if path.exists():
        frame = pd.concat([pd.read_csv(path), frame], ignore_index=True)
    frame.to_csv(path, index=False, lineterminator="\n")
    lines = ["# Test history", "", "One row per full run of `run_all_tests.py`. Runs before the first row were not logged. `docs/project_history.md` records what was reported then.", "",
             "| " + " | ".join(frame.columns) + " |", "|" + "---|" * len(frame.columns)]
    for values in frame.itertuples(index=False):
        lines.append("| " + " | ".join(_cell(v) for v in values) + " |")
    path.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return frame
