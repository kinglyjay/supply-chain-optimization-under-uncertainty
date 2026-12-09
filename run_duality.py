"""Layer 2: duality and sensitivity analysis. Run from the project root:

    .venv\\Scripts\\python.exe run_duality.py

Add --days 14 for the 14-day case (H1-H4): results in results/h14/duality.

All numbers come from solver runs. Exits with status 1 if verification fails.
"""
import argparse
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from northstar.data import generate  # noqa: E402
from northstar.lp import data as lp_data, duality, duality_report, sensitivity  # noqa: E402

EXPLAIN = {
    "mu": ("Plant capacity", "line hour", "Cost saved by one more line hour at that plant on that day"),
    "nu": ("Storage", "case of space", "Cost saved by room for one more case at end of that day"),
    "delta": ("Dock", "case/day", "Cost saved by being able to receive one more case that day"),
    "phi": ("Market fill rate", "case of allowance", "Cost saved if one more case may go unserved"),
    "eps": ("Ending stock", "case", "Cost of requiring one more case at the end of the last day"),
    "psi": ("Overtime cap", "line hour", "Cost saved by one more allowed overtime hour"),
    "xi": ("Lost-sales limit", "case", "Value of relaxing lost sales <= demand"),
}


def shadow_tables(inst, lp, d):
    x = duality.primal_values(lp)
    s = duality.slacks(inst, x)
    rows = []
    for name, (label, unit, meaning) in EXPLAIN.items():
        for key, value in d[name].items():
            full = key if isinstance(key, tuple) else (key,)
            rows.append({"type": label, "symbol": name, "key": "-".join(map(str, full)), "shadow_price": 0.0 if abs(value) < 1e-9 else value, "unit": f"CU per {unit}", "slack": s[name][key], "binding": abs(s[name][key]) <= 1e-6})
    full = pd.DataFrame(rows)
    summary = []
    for name, (label, unit, meaning) in EXPLAIN.items():
        part = full[full["symbol"] == name]
        if part.empty:
            continue
        nonzero = part[part["shadow_price"].abs() > 1e-6]
        summary.append({"Constraint": label, "Rows": len(part), "Binding": int(part["binding"].sum()), "Non-zero price": len(nonzero), "Largest price (CU)": part["shadow_price"].max(), "Sum of prices (CU)": part["shadow_price"].sum(), "Unit": f"CU per {unit}", "Meaning": meaning})
    return full, pd.DataFrame(summary)


def verify_prices(inst, lp, d):
    """Re-solve with each priced limit moved. The shadow price must sit between the two measured slopes."""
    m = lp.model
    rows = []
    groups = [("mu", m.capacity, 0.01, -1), ("nu", m.storage_limit, 1.0, -1), ("delta", getattr(m, "dock_limit", None), 1.0, -1), ("phi", m.fill_rate, 1.0, -1), ("eps", getattr(m, "ending_stock", None), 1.0, 1)]
    for name, block, step, sign in groups:
        for key, value in d[name].items():
            if abs(value) <= 1e-6:
                continue
            left, right = duality.row_slope(lp, lp.row(block[key]), step)
            predicted = sign * value
            ok = left is not None and right is not None and left - 1e-3 <= predicted <= right + 1e-3
            rows.append({"symbol": name, "key": "-".join(map(str, key if isinstance(key, tuple) else (key,))), "shadow_price": value, "predicted_dZ_dLimit": predicted, "measured_left_slope": left, "measured_right_slope": right, "matches": ok, "kink_here": left is not None and right is not None and abs(right - left) > 1e-3})
    return pd.DataFrame(rows)


def local_vs_resolve(inst, lp, d):
    """What a local range promises, tested by moving one number inside and beyond its range."""
    h = lp.highs
    m = lp.model
    rows_table, cols_table, base = sensitivity.ranging_tables(lp)
    out = []
    data = h.getLp()
    base_cols = list(h.getSolution().col_value)

    def plan_moved():
        return float(np.abs(np.array(h.getSolution().col_value) - np.array(base_cols)).sum())

    def test_row(label, constraint, parameter_label, flip=1):
        """flip = -1 where Pyomo stores the limit negated, so the table shows the real quantity."""
        row_index = lp.row(constraint)
        info = rows_table[rows_table["constraint"] == constraint.name].iloc[0]
        lower, upper = data.row_lower_[row_index], data.row_upper_[row_index]
        limit, dual = info["limit"], info["solver_dual_dZ_dLimit"]
        low, high = info["range_low"], info["range_high"]
        width = (high - low) if pd.notna(high) and pd.notna(low) else abs(limit) * 0.1
        points = [("Range low", low), ("Inside, below", (low + limit) / 2 if pd.notna(low) else None), ("Base", limit), ("Inside, above", (high + limit) / 2 if pd.notna(high) else None), ("Range high", high),
                  ("Beyond range, above", high + width if pd.notna(high) else None), ("Beyond range, below", low - width if pd.notna(low) else None)]
        shown = sorted([flip * low, flip * high]) if pd.notna(low) and pd.notna(high) else None
        names = {"Range low": "Range high", "Range high": "Range low", "Inside, below": "Inside, above", "Inside, above": "Inside, below", "Beyond range, above": "Beyond range, below", "Beyond range, below": "Beyond range, above", "Base": "Base"}
        for where, value in points:
            if value is None or pd.isna(value):
                continue
            h.changeRowBounds(row_index, value if lower > -1e30 else lower, value if upper < 1e30 else upper)
            h.run()
            status = h.getModelStatus().name
            actual = h.getInfo().objective_function_value if status == "kOptimal" else None
            out.append({"Item": label, "Kind": parameter_label, "Point": where if flip == 1 else names[where], "Value": flip * value, "Linear prediction": base + dual * (value - limit), "Re-solved cost": actual, "Prediction error": None if actual is None else base + dual * (value - limit) - actual,
                        "Status": status.replace("k", "", 1), "Range": f"{shown[0]:,.3f} to {shown[1]:,.3f}" if shown else "open"})
        h.changeRowBounds(row_index, lower, upper)
        h.run()

    def test_col(label, name):
        info = cols_table[cols_table["variable"] == name].iloc[0]
        j = int(cols_table.index[cols_table["variable"] == name][0])
        cost, value = info["cost"], info["value"]
        low, high = info["cost_low"], info["cost_high"]
        width = (high - low) if pd.notna(high) and pd.notna(low) else max(abs(cost), 1.0) * 0.5
        points = [("Range low", low), ("Inside, below", (low + cost) / 2 if pd.notna(low) else None), ("Inside, above", (high + cost) / 2 if pd.notna(high) else None), ("Range high", high),
                  ("Beyond range, above", high + width if pd.notna(high) else None), ("Beyond range, below", low - width if pd.notna(low) else None)]
        for where, point in points:
            if point is None or pd.isna(point):
                continue
            h.changeColCost(j, point)
            h.run()
            status = h.getModelStatus().name
            actual = h.getInfo().objective_function_value if status == "kOptimal" else None
            out.append({"Item": label, "Kind": "Cost of one variable", "Point": where, "Value": point, "Linear prediction": base + value * (point - cost), "Re-solved cost": actual, "Prediction error": None if actual is None else base + value * (point - cost) - actual,
                        "Status": status.replace("k", "", 1), "Range": f"{low:,.3f} to {high:,.3f}" if pd.notna(low) and pd.notna(high) else "open", "Plan moved (cases)": plan_moved()})
        h.changeColCost(j, cost)
        h.run()

    (plant, day), _ = max(d["mu"].items(), key=lambda kv: kv[1])
    test_row(f"Line hours, {plant} day {day}", m.capacity[plant, day], "Limit of one row")
    positive = [(k, v) for k, v in d["delta"].items() if v > 1e-6]
    if positive:
        (node, day2), _ = max(positive, key=lambda kv: kv[1])
        test_row(f"Dock, {node} day {day2}", m.dock_limit[node, day2], "Limit of one row")
    test_row("Demand, M5 F1 day 10", m.market_balance["M5", "F1", 10], "Limit of one row", flip=-1)
    made = {k: v for k, v in duality.primal_values(lp).items() if k[0] == "make"}
    _, p, f, t = max(made, key=made.get)
    test_col(f"Unit cost, {p} {f} day {t}", f"make[{p},{f},{t}]")
    shipped = {k: v for k, v in duality.primal_values(lp).items() if k[0] == "ship"}
    _, a, g, s = max(shipped, key=shipped.get)
    test_col(f"Transport cost, {a} {g} day {s}", f"ship[{a},{g},{s}]")
    return pd.DataFrame(out), rows_table, cols_table


def dual_uniqueness(inst, d):
    """Compare HiGHS's duals with those from solving the dual LP separately."""
    _, _, model = duality.solve_dual(inst)
    other = duality.dual_values(model)
    rows = []
    for name in ("lam", "mu", "nu", "delta", "phi", "eps", "psi", "xi"):
        if not d[name]:
            continue
        differences = [abs(d[name][k] - other[name][k]) for k in d[name]]
        rows.append({"Dual": name, "Rows": len(differences), "Rows that differ": sum(v > 1e-6 for v in differences), "Largest difference (CU)": max(differences)})
    return pd.DataFrame(rows)


def case_value_kinks(inst, lp, d):
    """Where HiGHS and the dual LP disagree on a case's value, measure both one-sided slopes."""
    _, _, model = duality.solve_dual(inst)
    other = duality.dual_values(model)
    m = lp.model
    rows = []
    for key, value in d["lam"].items():
        if abs(value - other["lam"][key]) <= 1e-6:
            continue
        node, family, day = key
        if node in inst.plants:
            row, sign = m.plant_balance[key], duality._coef(m.plant_balance[key], m.make[key])
        elif node in inst.dcs:
            row, sign = m.dc_balance[key], -duality._coef(m.dc_balance[key], m.stock[key])
        else:
            row, sign = m.market_balance[key], duality._coef(m.market_balance[key], m.short[key])
        left, right = duality.row_slope(lp, lp.row(row), 0.001)
        if sign < 0:
            left, right = -right, -left
        low, high = sorted([value, other["lam"][key]])
        rows.append({"Node": node, "Family": family, "Day": day, "HiGHS value": value, "Dual LP value": other["lam"][key], "Measured slope, one case less": left, "Measured slope, one case more": right,
                     "Both values lie within the slopes": left - 1e-3 <= low and high <= right + 1e-3})
    return pd.DataFrame(rows)


def opening_stock_test(inst):
    """Case values below zero say opening stock is more than the plan wants. Test that directly."""
    rows = []
    base = duality.solve_primal(inst).objective
    for factor in (0.25, 0.5, 0.75, 0.9, 1.0, 1.1, 1.25):
        stock = {k: v * factor if k[0] in inst.dcs else v for k, v in inst.initial_inventory.items()}
        lp = duality.solve_primal(replace(inst, initial_inventory=stock))
        rows.append({"DC opening stock multiplier": factor, "Status": lp.status, "Total cost": lp.objective, "Change from base %": None if lp.objective is None else (lp.objective / base - 1) * 100})
    return pd.DataFrame(rows)


def bottleneck_causes(root, config, inst):
    """Does the capacity bottleneck come from the plant, or from a rule or cost assumption?"""
    base = lp_data.base_options(config)
    cut = lambda i: lp_data.truncate(i, inst.horizon)  # same horizon as the base (unchanged on 21 days)
    cases = {
        "Base": inst,
        "Without the ending-stock rule": cut(lp_data.load_instance(root, config, replace(base, ending_stock=False))),
        "Holding costs x 0.1": sensitivity.scaled(inst, "holding", 0.1),
        "Realistic-cost preset": cut(lp_data.load_instance(root, config, preset="realistic_costs")),
        "Demand x 1.3": sensitivity.scaled(inst, "demand", 1.3),
    }
    rows = []
    for label, test in cases.items():
        lp = duality.solve_primal(test)
        d = duality.extract_duals(lp, test)
        priced = sorted(f"{p} day {t}" for (p, t), v in d["mu"].items() if v > 1e-6)
        rows.append({"Case": label, "Total cost": lp.objective, "Priced capacity rows": len(priced), "Sum of capacity prices": sum(d["mu"].values()), "Largest capacity price": max(d["mu"].values()), "Where": ", ".join(priced[:8]) + (" ..." if len(priced) > 8 else "") or "None"})
    return pd.DataFrame(rows)


def envelope_check(inst):
    """dZ/dH for one plant across all days: compare three separate measurements."""
    rows = []
    step = 0.001
    for plant in inst.plants:
        lp = duality.solve_primal(inst)
        d = duality.extract_duals(lp, inst)
        mu = sum(d["mu"][plant, t] for t in inst.periods)
        up = duality.solve_primal(replace(inst, line_hours={**inst.line_hours, plant: inst.line_hours[plant] + step})).objective
        down = duality.solve_primal(replace(inst, line_hours={**inst.line_hours, plant: inst.line_hours[plant] - step})).objective
        rows.append({"Plant": plant, "Base hours per day": inst.line_hours[plant], "Sum of shadow prices": mu, "Envelope prediction, -sum": -mu, "Measured slope, hours lower": (lp.objective - down) / step, "Measured slope, hours higher": (up - lp.objective) / step})
    return pd.DataFrame(rows)


def lane_values(inst, lp, d):
    """Transport has no limit row in this LP, so its dual information is the lane's reduced cost."""
    rc = duality.reduced_costs(inst, d)
    x = duality.primal_values(lp)
    rows = []
    for a, lane in inst.lanes.items():
        keys = [k for k in rc if k[0] == "ship" and k[1] == a]
        total = sum(x[k] for k in keys)
        rows.append({"Lane": a, "Lead days": lane.lead_time, "Cost per case": lane.unit_cost, "Total cases": total, "Days used (of possible)": f"{sum(x[k] > 1e-6 for k in keys) // 1} / {len(keys)}", "Smallest reduced cost": min(rc[k] for k in keys), "Price cut needed to be used more": min((rc[k] for k in keys if x[k] <= 1e-6), default=0.0)})
    return pd.DataFrame(rows)


def dual_objective_terms(inst, d):
    """The dual objective, split by constraint family. They must sum to the primal cost."""
    F, T = inst.families, inst.periods
    b = duality.right_hand_sides(inst)
    return pd.DataFrame([
        ("Demand served, valued at lambda", sum(inst.demand[k, f, t] * d["lam"][k, f, t] for k in inst.markets for f in F for t in T)),
        ("Opening stock, valued at lambda", -sum(inst.initial_inventory[n, f] * d["lam"][n, f, 1] for n in inst.stock_nodes for f in F)),
        ("Plant capacity, -H x mu", -sum(inst.line_hours[p] * d["mu"][p, t] for p, t in d["mu"])),
        ("Overtime cap", -sum(inst.overtime_cap[p] * d["psi"][p, t] for p, t in d["psi"])),
        ("Storage, -S x nu", -sum(inst.storage[n] * d["nu"][n, t] for n, t in d["nu"])),
        ("Dock, -B x delta", -sum(duality.dock_limit(inst, n, t) * d["delta"][n, t] for n, t in d["delta"])),
        ("Fill rate", -sum((1 - inst.fill_rate[k]) * sum(inst.demand[k, f, t] for f in F for t in T) * d["phi"][k] for k in d["phi"])),
        ("Lost-sales limit", -sum(inst.demand[key] * d["xi"][key] for key in d["xi"])),
        ("Ending stock, +E x eps", sum(inst.ending_stock[key] * d["eps"][key] for key in d["eps"])),
    ], columns=["Dual objective term", "CU"])


def tornado(inst, lp):
    rows = []
    for parameter, (label, _) in sensitivity.EXPERIMENTS.items():
        row = {"Parameter": label}
        for factor, name in ((0.9, "minus_10"), (1.1, "plus_10")):
            test = duality.solve_primal(sensitivity.scaled(inst, parameter, factor))
            row[name] = None if test.objective is None else (test.objective / lp.objective - 1) * 100
        rows.append(row)
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=21, choices=[14, 21])
    args = ap.parse_args()
    config = generate.load_config(ROOT)
    out = ROOT / "results" / ("h14/duality" if args.days != 21 else "duality")
    (out / "figures").mkdir(parents=True, exist_ok=True)
    inst = lp_data.truncate(lp_data.load_instance(ROOT, config), args.days)
    lp = duality.solve_primal(inst)
    d = duality.extract_duals(lp, inst)
    checks, values = duality.verify(inst, lp, d)
    failed = [c for c in checks if not c[1]]
    for name, passed, detail in checks:
        print(f"{'PASS' if passed else 'FAIL'}  {name}: {detail}")
    degeneracy = duality.degeneracy(lp, d, inst)
    print(degeneracy)
    pd.DataFrame(checks, columns=["check", "passed", "detail"]).to_csv(out / "verification.csv", index=False, lineterminator="\n")
    pd.DataFrame(list(degeneracy.items()), columns=["measure", "count"]).to_csv(out / "degeneracy.csv", index=False, lineterminator="\n")

    full, summary = shadow_tables(inst, lp, d)
    full.to_csv(out / "shadow_prices_all.csv", index=False, lineterminator="\n")
    summary.to_csv(out / "shadow_summary.csv", index=False, lineterminator="\n")
    lam = pd.DataFrame([{"node_id": k[0], "product_id": k[1], "day": k[2], "value_of_a_case": v} for k, v in d["lam"].items()])
    lam.to_csv(out / "case_values_lambda.csv", index=False, lineterminator="\n")
    checked = verify_prices(inst, lp, d)
    checked.to_csv(out / "shadow_price_checks.csv", index=False, lineterminator="\n")
    print(f"Shadow prices checked by re-solve: {len(checked)}, matching: {int(checked['matches'].sum())}, at a kink: {int(checked['kink_here'].sum())}")

    local, rows_table, cols_table = local_vs_resolve(inst, lp, d)
    local.to_csv(out / "local_vs_resolve.csv", index=False, lineterminator="\n")
    rows_table.to_csv(out / "ranging_limits.csv", index=False, lineterminator="\n")
    cols_table.to_csv(out / "ranging_costs.csv", index=False, lineterminator="\n")

    experiments = sensitivity.run_experiments(inst)
    experiments.to_csv(out / "sensitivity_experiments.csv", index=False, lineterminator="\n")
    swing = tornado(inst, lp)
    swing.to_csv(out / "sensitivity_plus_minus_10.csv", index=False, lineterminator="\n")

    grid = np.arange(4.0, 24.01, 0.5)
    envelope = pd.concat([sensitivity.envelope_curve(inst, p, sorted({*grid, inst.line_hours[p]})) for p in inst.plants], ignore_index=True)
    envelope.to_csv(out / "envelope_curves.csv", index=False, lineterminator="\n")

    extras = {
        "uniqueness": dual_uniqueness(inst, d),
        "kinks": case_value_kinks(inst, lp, d),
        "opening_stock": opening_stock_test(inst),
        "causes": bottleneck_causes(ROOT, config, inst),
        "envelope_check": envelope_check(inst),
        "lanes": lane_values(inst, lp, d),
        "terms": dual_objective_terms(inst, d),
    }
    for name, table in extras.items():
        table.to_csv(out / f"{name}.csv", index=False, lineterminator="\n")
        print(f"\n{name}\n{table.to_string(index=False)}")
    terms_total = extras["terms"]["CU"].sum()
    print(f"\nDual objective terms sum to {terms_total:,.4f}")
    if abs(terms_total - lp.objective) > 1e-3:
        failed.append(("Dual terms", False, "sum differs from the primal"))

    duality_report.write_all(inst, lp, d, checks, values, degeneracy, summary, full, checked, local, experiments, swing, envelope, lam, extras, out)
    print(f"Written to {out}")
    sys.exit(1 if failed or not checked["matches"].all() else 0)


if __name__ == "__main__":
    main()
