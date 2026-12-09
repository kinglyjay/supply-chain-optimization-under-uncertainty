"""Why doesn't the per-market fill-rate constraint bind in the base LP?

Run from the project root:  .venv\\Scripts\\python.exe experiments\\fill_rate_diagnostic.py

Read-only with respect to the project: every experiment changes an in-memory copy of the
instance or model. Nothing under data/, config/ or src/ is written. Output goes to
results/fill_rate_diagnostic/. Exits with status 1 if a verification check fails.
"""
import sys
from dataclasses import replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import pyomo.environ as pyo
from pyomo.contrib.appsi.solvers import Highs
from pyomo.repn import generate_standard_repn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from northstar.data import generate  # noqa: E402
from northstar.data.report import BASE, COLORS, STYLES, _md_table, _style  # noqa: E402
from northstar.lp import data as lp_data, duality, model, results, sensitivity, validation  # noqa: E402

OUT = ROOT / "results" / "fill_rate_diagnostic"
TOL = 1e-6


def solve(inst, remove_fill=False):
    """Solve a copy of the model. Returns status, tables, and shadow prices where they exist."""
    m = model.build_model(inst)
    if remove_fill:
        m.fill_rate.deactivate()
    opt = Highs()
    opt.highs_options = {"solver": "simplex", "output_flag": False}
    opt.config.load_solution = False
    outcome = opt.solve(m)
    status = str(outcome.termination_condition).rsplit(".", 1)[-1]
    if status == "unknown":
        # HiGHS's presolve can stop at "infeasible or unbounded" without deciding. Solve again without it.
        opt.highs_options = {"solver": "simplex", "output_flag": False, "presolve": "off"}
        outcome = opt.solve(m)
        status = str(outcome.termination_condition).rsplit(".", 1)[-1]
    if status != "optimal":
        return {"status": status, "objective": None, "highs_status": opt._solver_model.getModelStatus().name}
    outcome.solution_loader.load_vars()
    raw = opt.get_duals()
    report = type("R", (), {"objective": float(outcome.best_feasible_objective), "status": "optimal"})()
    solution = results.extract(m, inst, report)
    phi = {k: (0.0 if remove_fill else -raw[m.fill_rate[k]]) for k in inst.markets}
    mu = {key: -raw[m.capacity[key]] for key in m.capacity}
    return {"status": status, "objective": report.objective, "solution": solution, "phi": phi, "mu": mu, "model": m, "raw": raw}


def fill_table(inst, sol):
    rows = []
    for k in inst.markets:
        part = sol.shortages[sol.shortages["node_id"] == k]
        demand, lost = part["demand"].sum(), part["shortage"].sum()
        rows.append({"Market": k, "Demand (cases)": demand, "Lost (cases)": lost, "Achieved fill": 1 - lost / demand, "Required fill": inst.fill_rate[k], "Slack (points)": (1 - lost / demand - inst.fill_rate[k]) * 100, "Allowed lost (cases)": (1 - inst.fill_rate[k]) * demand, "Unused allowance (cases)": (1 - inst.fill_rate[k]) * demand - lost})
    return pd.DataFrame(rows)


def constraint_checks(inst, run):
    """Verify the constraint from the model's own row, and the quantities from the solution tables."""
    m, sol = run["model"], run["solution"]
    F, T = inst.families, inst.periods
    checks = []

    def add(market, check, value, expected, passed):
        checks.append({"Market": market, "Check": check, "Obtained": value, "Expected": expected, "Passed": bool(passed)})

    for k in inst.markets:
        row = m.fill_rate[k]
        repn = generate_standard_repn(row.body)
        names = sorted(v.name for v in repn.linear_vars)
        wanted = sorted(f"short[{k},{f},{t}]" for f in F for t in T)
        add(k, "Row sums exactly this market's lost sales, both families, all 21 days", f"{len(names)} terms", f"{len(wanted)} terms", names == wanted)
        add(k, "Every coefficient in the row is 1", f"{min(repn.linear_coefs):g} to {max(repn.linear_coefs):g}", "1", all(abs(c - 1) < 1e-12 for c in repn.linear_coefs))
        demand = sum(inst.demand[k, f, t] for f in F for t in T)
        limit = pyo.value(row.upper)
        add(k, "Right-hand side = (1 - 0.95) x total demand", f"{limit:,.4f}", f"{0.05 * demand:,.4f}", abs(limit - (1 - inst.fill_rate[k]) * demand) < 1e-6)
        add(k, "Row is an upper limit, with no lower limit", f"has upper {row.has_ub()}, has lower {row.has_lb()}", "True, False", row.has_ub() and not row.has_lb())

        short = sol.shortages[sol.shortages["node_id"] == k]
        table_demand = short["demand"].sum()
        add(k, "Demand in the solution table equals the data's forecast", f"{table_demand:,.4f}", f"{demand:,.4f}", abs(table_demand - demand) < 1e-6)
        arrived = sol.shipments[sol.shipments["dest"] == k]["cases"].sum()
        opening = sum(inst.initial_inventory[k, f] for f in F)
        ending = sol.inventory[(sol.inventory["node_id"] == k) & (sol.inventory["day"] == T[-1])]["cases"].sum()
        supplied = opening + arrived - ending
        lost = short["shortage"].sum()
        add(k, "Supplied + lost = demand. Supplied = opening + arrivals - ending stock", f"{supplied:,.4f} + {lost:,.4f} = {supplied + lost:,.4f}", f"{table_demand:,.4f}", abs(supplied + lost - table_demand) < 1e-4)
        add(k, "Fill rate agrees: supplied / demand = 1 - lost / demand", f"{supplied / table_demand:.8f}", f"{1 - lost / table_demand:.8f}", abs(supplied / table_demand - (1 - lost / table_demand)) < 1e-8)
        activity = pyo.value(row.body)
        add(k, "The row's value equals the table's lost sales", f"{activity:,.6f}", f"{lost:,.6f}", abs(activity - lost) < 1e-6)
    return pd.DataFrame(checks)


def capacity_table(inst, sol):
    hours = sol.production.groupby(["node_id", "day"])["line_hours"].sum().reset_index()
    overtime = {(r.node_id, r.day): r.hours for r in sol.overtime.itertuples()}
    rows = []
    for r in hours.itertuples():
        limit = inst.line_hours[r.node_id]
        rows.append({"Plant": r.node_id, "Day": r.day, "Line hours used": r.line_hours, "Line hours available": limit, "Overtime hours": overtime.get((r.node_id, r.day), 0.0), "Utilization": r.line_hours / limit, "At capacity": r.line_hours >= limit - 1e-6})
    return pd.DataFrame(rows)


def inventory_table(inst, sol):
    rows = []
    for n in [*inst.plants, *inst.dcs, *inst.markets]:
        for f in inst.families:
            part = sol.inventory[(sol.inventory["node_id"] == n) & (sol.inventory["product_id"] == f)]
            opening, ending = inst.initial_inventory[n, f], part[part["day"] == inst.horizon]["cases"].iloc[0]
            target = inst.ending_stock.get((n, f), 0.0)
            kind = "Plant" if n in inst.plants else "DC" if n in inst.dcs else "Market"
            rows.append({"Node": n, "Type": kind, "Family": f, "Opening": opening, "Average end of day": part["cases"].mean(), "Highest": part["cases"].max(), "Ending, day 21": ending, "Required at end": target, "Ending above requirement": max(ending - target, 0.0), "Days with no stock": int((part["cases"] <= TOL).sum())})
    frame = pd.DataFrame(rows)
    numbers = frame.select_dtypes("number").columns
    frame[numbers] = frame[numbers].mask(frame[numbers].abs() < 1e-7, 0.0)  # removes solver round-off such as -0.0
    return frame


def lost_table(inst, sol):
    rows = []
    for k in inst.markets:
        for f in inst.families:
            part = sol.shortages[(sol.shortages["node_id"] == k) & (sol.shortages["product_id"] == f)]
            rows.append({"Market": k, "Family": f, "Demand": part["demand"].sum(), "Lost sales": part["shortage"].sum(), "Largest single-day value": part["shortage"].max(), "Days above zero (1e-9)": int((part["shortage"] > 1e-9).sum())})
    return pd.DataFrame(rows)


def margin_table(inst, d):
    """Compare the penalty for losing a case with what it costs to serve one."""
    rows = []
    for k in inst.markets:
        for f in inst.families:
            cheapest = min(
                inst.unit_cost[p, f] + inst.lanes[f"{p}-{dc}"].unit_cost + inst.lanes[f"{dc}-{k}"].unit_cost
                for p in inst.plants for dc in inst.dcs
            )
            # Day 1 is excluded: its value sits at a kink, because opening stock equals demand exactly.
            values = [d["lam"][k, f, t] for t in inst.periods if t > 1]
            penalty = inst.shortage_penalty[k, f]
            rows.append({"Market": k, "Family": f, "Penalty for a lost case": penalty, "Cheapest make-and-deliver cost": cheapest, "Penalty / cheapest cost": penalty / cheapest,
                         "Highest actual cost to serve one more case": max(values), "Penalty minus that cost": penalty - max(values), "Penalty could fall to (multiple)": max(values) / penalty})
    return pd.DataFrame(rows)


def best_possible_fill(label, inst, run):
    """For a case that didn't solve: can the fill targets physically be met?

    Two tests, with the fill-rate constraint removed and lost sales very expensive:
      1. Network: every lost case has the same large penalty, which finds the fewest cases the
         network can lose. If that exceeds the total allowance, the targets can't all be met.
      2. Each market alone: only that market has the large penalty, which finds its best possible
         fill with absolute priority. If that's below target, the target can't be met there.
    Either result is a proof, because no other plan could do better than these.
    """
    big = 1e5
    row = {"Experiment": label, "Reported status": run["status"], "HiGHS status": run.get("highs_status", "")}
    open_fill = {k: 0.0 for k in inst.markets}
    network = solve(replace(inst, shortage_penalty={key: big for key in inst.shortage_penalty}, fill_rate=open_fill), remove_fill=True)
    row["Relaxed model status"] = network["status"]
    if network["status"] != "optimal":
        row["Conclusion"] = "Infeasible even without the fill-rate constraint, so another limit is the cause" if network["status"] == "infeasible" else "Not resolved"
        return row
    fewest = lost_of(network)
    allowed = sum((1 - inst.fill_rate[k]) * sum(inst.demand[k, f, t] for f in inst.families for t in inst.periods) for k in inst.markets)
    best = {}
    for k in inst.markets:
        penalties = {key: (big if key[0] == k else 0.0) for key in inst.shortage_penalty}
        alone = solve(replace(inst, shortage_penalty=penalties, fill_rate=open_fill), remove_fill=True)
        part = alone["solution"].shortages
        part = part[part["node_id"] == k]
        best[k] = 1 - part["shortage"].sum() / part["demand"].sum()
    worst = min(best, key=best.get)
    row.update({"Fewest cases the network can lose": fewest, "Total allowed at the targets": allowed, "Lowest best-possible market fill": best[worst], "That market": worst, "Required fill": inst.fill_rate[worst]})
    network_proof = fewest > allowed + 1e-6
    market_proof = best[worst] < inst.fill_rate[worst] - 1e-9
    if network_proof or market_proof:
        reasons = []
        if network_proof:
            reasons.append("the network must lose more than the total allowance")
        if market_proof:
            reasons.append(f"{worst} can't reach its target even with absolute priority")
        row["Conclusion"] = "Proven infeasible: " + " and ".join(reasons)
    else:
        row["Conclusion"] = "Not proven by these tests: needs another look"
    return row


def experiment_row(label, kind, inst, run, base_objective, note=""):
    row = {"Experiment": label, "Kind": kind, "Status": run["status"], "Note": note}
    if run["status"] != "optimal":
        return row
    sol = run["solution"]
    table = fill_table(inst, sol)
    made = sol.production.groupby("node_id")["cases"].sum()
    stock = sol.inventory.groupby("day")["cases"].sum()
    checks = validation.validate_solution(inst, sol)
    row.update({
        "Total cost": run["objective"], "Change from base %": (run["objective"] / base_objective - 1) * 100,
        "Lowest market fill": table["Achieved fill"].min(), "Highest market fill": table["Achieved fill"].max(), "Lost cases": table["Lost (cases)"].sum(),
        "Production (cases)": made.sum(), "P1 production": made["P1"], "P2 production": made["P2"], "Overtime hours": sol.overtime["hours"].sum() if not sol.overtime.empty else 0.0,
        "Average total stock": stock.mean(), "Ending total stock": stock.iloc[-1],
        "Markets at the fill limit": int(sum(abs(s) <= 1e-7 for s in table["Unused allowance (cases)"])), "Sum of fill prices": sum(run["phi"].values()), "Sum of capacity prices": sum(run["mu"].values()),
        "Validator failures": len([c for c in checks if not c.passed]),
    })
    return row


def find_threshold(inst, test, low, high, tolerance=0.0005):
    """Bisect the penalty multiplier at which test(result) changes from True (at low) to False (at high)."""
    while high - low > tolerance:
        middle = (low + high) / 2
        run = solve(sensitivity.scaled(inst, "shortage", middle))
        if test(run):
            low = middle
        else:
            high = middle
    return low, high


def no_overtime(inst):
    return replace(inst, overtime_cap={p: 0.0 for p in inst.plants})


def family_prices(inst):
    """Demand-weighted price per case, using the penalty, which equals the real M5 price."""
    prices = {}
    for f in inst.families:
        demand = {k: sum(inst.demand[k, f, t] for t in inst.periods) for k in inst.markets}
        prices[f] = sum(inst.shortage_penalty[k, f] * demand[k] for k in inst.markets) / sum(demand.values())
    return prices


def cost_share(inst, share):
    """Unit costs set to a share of price, keeping the plants' relative gap for each family."""
    prices = family_prices(inst)
    unit = {}
    for f in inst.families:
        mean = sum(inst.unit_cost[p, f] for p in inst.plants) / len(inst.plants)
        for p in inst.plants:
            unit[p, f] = share * prices[f] * inst.unit_cost[p, f] / mean
    return replace(inst, unit_cost=unit)


def upstream_opening(inst, factor):
    """Plant and DC opening stock scaled. Market opening stock stays."""
    stock = {k: (v if k[0] in inst.markets else v * factor) for k, v in inst.initial_inventory.items()}
    return replace(inst, initial_inventory=stock)


def no_market_opening(inst, target):
    stock = {k: (0.0 if k[0] in inst.markets else v) for k, v in inst.initial_inventory.items()}
    return replace(inst, initial_inventory=stock, fill_rate={k: target for k in inst.markets})


def find_capacity_threshold(inst, low, high, tolerance=0.001):
    """Capacity multiple below which lost sales first appear, with overtime still allowed."""
    while high - low > tolerance:
        middle = (low + high) / 2
        run = solve(sensitivity.scaled(inst, "capacity", middle))
        if run["status"] == "optimal" and lost_of(run) <= 1e-6:
            high = middle
        else:
            low = middle
    return low, high


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    config = generate.load_config(ROOT)
    inst = lp_data.load_instance(ROOT, config)
    base = solve(inst)
    sol = base["solution"]
    d = duality.extract_duals(duality.solve_primal(inst), inst)
    objective = base["objective"]
    tables = {}

    tables["1_market_fill"] = fill_table(inst, sol)
    tables["2_constraint_checks"] = constraint_checks(inst, base)
    tables["3_capacity_by_plant_day"] = capacity_table(inst, sol)
    tables["4_inventory"] = inventory_table(inst, sol)
    tables["5_lost_sales"] = lost_table(inst, sol)
    tables["6_cost_margins"] = margin_table(inst, d)

    # Required experiments. Each changes one thing from the base case.
    required = [
        ("Base case", inst, False, "Fill target 95%, C = 1.75"),
        ("Fill-rate constraint removed", replace(inst, fill_rate={k: 0.0 for k in inst.markets}), True, "Constraint switched off in this copy"),
        ("Fill target 98%", replace(inst, fill_rate={k: 0.98 for k in inst.markets}), False, ""),
        ("Fill target 99%", replace(inst, fill_rate={k: 0.99 for k in inst.markets}), False, ""),
        ("Capacity C = 1.5", lp_data.load_instance(ROOT, config, tightness=1.5), False, ""),
    ]
    rows, by_market = [], []
    for label, test, remove, note in required:
        run = solve(test, remove)
        rows.append(experiment_row(label, "Required", test, run, objective, note))
        if run["status"] == "optimal":
            by_market.append(fill_table(test, run["solution"]).assign(Experiment=label))

    # Supporting experiments: can the constraint bind at all, and what would make it?
    low_penalty = sensitivity.scaled(inst, "shortage", 0.1)
    support = [
        ("Fill target 100%", replace(inst, fill_rate={k: 1.0 for k in inst.markets}), False, "No lost sales allowed"),
        ("Penalty x 0.1, target 95%", low_penalty, False, "Tests that the constraint works when it's needed"),
        ("Penalty x 0.1, constraint removed", replace(low_penalty, fill_rate={k: 0.0 for k in inst.markets}), True, "What the constraint protects against"),
        ("Penalty x 0, constraint removed", replace(sensitivity.scaled(inst, "shortage", 0.0), fill_rate={k: 0.0 for k in inst.markets}), True, "Losing sales is free"),
        ("Capacity x 0.5", sensitivity.scaled(inst, "capacity", 0.5), False, "Overtime still allowed"),
        ("Capacity x 0.3", sensitivity.scaled(inst, "capacity", 0.3), False, "Overtime still allowed"),
        ("Capacity x 0.2", sensitivity.scaled(inst, "capacity", 0.2), False, "Overtime still allowed"),
        ("Capacity x 0.1", sensitivity.scaled(inst, "capacity", 0.1), False, "Overtime still allowed"),
        ("Capacity x 0.05", sensitivity.scaled(inst, "capacity", 0.05), False, "Overtime still allowed"),
        ("Capacity x 0.5, no overtime", no_overtime(sensitivity.scaled(inst, "capacity", 0.5)), False, "Overtime switched off"),
        ("Capacity x 0.4, no overtime", no_overtime(sensitivity.scaled(inst, "capacity", 0.4)), False, "Overtime switched off"),
        ("Unit cost 70% of price", cost_share(inst, 0.7), False, "Dataset test: unit costs raised"),
        ("Unit cost 80% of price", cost_share(inst, 0.8), False, "Dataset test: unit costs raised"),
        ("Unit cost 90% of price", cost_share(inst, 0.9), False, "Dataset test: unit costs raised"),
        ("Plant and DC opening stock x 0.5", upstream_opening(inst, 0.5), False, "Inventory test: market opening stock kept"),
        ("Plant and DC opening stock x 0.25", upstream_opening(inst, 0.25), False, "Inventory test: market opening stock kept"),
        ("No plant or DC opening stock", upstream_opening(inst, 0.0), False, "Inventory test: market opening stock kept"),
        ("No opening market stock, target 95%", no_market_opening(inst, 0.95), False, "Formulation test: day 1 can't be served"),
        ("No opening market stock, target 94%", no_market_opening(inst, 0.94), False, "Formulation test: day 1 can't be served"),
    ]
    unsolved = []
    for label, test, remove, note in support:
        run = solve(test, remove)
        rows.append(experiment_row(label, "Supporting", test, run, objective, note))
        if run["status"] == "optimal":
            by_market.append(fill_table(test, run["solution"]).assign(Experiment=label))
        else:
            unsolved.append(best_possible_fill(label, test, run))
    tables["9_cases_that_did_not_solve"] = pd.DataFrame(unsolved)

    tables["7_experiments"] = pd.DataFrame(rows)
    tables["7_experiments_by_market"] = pd.concat(by_market, ignore_index=True)

    # Exact penalty levels where behaviour changes, found by bisection.
    lost_starts = find_threshold(inst, lambda r: lost_of(r) > 1e-6, 0.3, 1.0)
    all_at_limit = find_threshold(inst, lambda r: sum(r["phi"].values()) > 1e-9, 0.02, 0.5)
    capacity_starts = find_capacity_threshold(inst, 0.3, 0.5)
    prediction = tables["6_cost_margins"]["Penalty could fall to (multiple)"].max()
    tables["8_penalty_thresholds"] = pd.DataFrame([
        {"Event": "Below this penalty multiple, some sales start to be lost", "Multiple between": f"{lost_starts[0]:.4f} and {lost_starts[1]:.4f}", "Note": f"Re-solved. The duals predict {prediction:.4f}"},
        {"Event": "Below this penalty multiple, the 95% target starts to bind", "Multiple between": f"{all_at_limit[0]:.4f} and {all_at_limit[1]:.4f}", "Note": "Re-solved"},
        {"Event": "Below this capacity multiple, some sales start to be lost", "Multiple between": f"{capacity_starts[0]:.4f} and {capacity_starts[1]:.4f}", "Note": "Re-solved, with overtime allowed"},
    ])
    prices = family_prices(inst)
    tables["6b_cost_share_of_price"] = pd.DataFrame([
        {"Plant": p, "Family": f, "Unit cost": inst.unit_cost[p, f], "Demand-weighted price per case": prices[f], "Unit cost as share of price": inst.unit_cost[p, f] / prices[f]}
        for p in inst.plants for f in inst.families
    ])

    for name, table in tables.items():
        table.to_csv(OUT / f"{name}.csv", index=False, lineterminator="\n")
    write_report(tables, inst)
    charts(tables, inst)

    print(tables["1_market_fill"].to_string(index=False))
    print(tables["7_experiments"][["Experiment", "Status", "Total cost", "Lowest market fill", "Lost cases", "Production (cases)", "Average total stock", "Overtime hours", "Markets at the fill limit", "Sum of fill prices", "Validator failures"]].to_string(index=False))
    print(tables["6_cost_margins"].round(3).to_string(index=False))
    print(tables["8_penalty_thresholds"].to_string(index=False))
    failed = tables["2_constraint_checks"][~tables["2_constraint_checks"]["Passed"]]
    print(tables["9_cases_that_did_not_solve"].to_string(index=False))
    print(f"Constraint checks: {len(tables['2_constraint_checks']) - len(failed)} of {len(tables['2_constraint_checks'])} passed")
    sys.exit(1 if len(failed) else 0)


def lost_of(run):
    return run["solution"].shortages["shortage"].sum() if run["status"] == "optimal" else float("nan")


def write_report(tables, inst):
    capacity = tables["3_capacity_by_plant_day"]
    summary = capacity.groupby("Plant").agg(Mean_utilization=("Utilization", "mean"), Days_at_capacity=("At capacity", "sum"), Overtime_hours=("Overtime hours", "sum")).reset_index()
    wide = capacity.assign(Utilization=(capacity["Utilization"] * 100).round(1)).pivot(index="Day", columns="Plant", values="Utilization").reset_index()
    inventory = tables["4_inventory"]
    grouped = inventory.groupby("Type")[["Opening", "Average end of day", "Ending, day 21", "Required at end", "Ending above requirement"]].sum().reset_index()
    lines = [
        "# Fill-rate diagnostic: tables", "",
        "Generated by `experiments/fill_rate_diagnostic.py`. Explanation is in `docs/fill_rate_diagnostic.md`. Each experiment changes an in-memory copy only.", "",
        "## 1. Achieved fill rates", "", _md_table(tables["1_market_fill"], "{:,.4f}"), "",
        "## 2. Constraint verification", "", _md_table(tables["2_constraint_checks"]), "",
        "## 3. Capacity utilization", "", _md_table(summary, "{:,.3f}"), "", "Utilization % by day:", "", _md_table(wide, "{:,.1f}"), "",
        "## 4. Inventory", "", "Sums by type (for days, average is the sum of each node-family's average):", "", _md_table(grouped), "", _md_table(inventory), "",
        "## 5. Lost sales", "", _md_table(tables["5_lost_sales"], "{:,.6f}"), "",
        "## 6. Cost margins", "", "Day 1 is excluded from actual cost to serve, because its value sits at a kink.", "", _md_table(tables["6_cost_margins"]), "",
        "Unit cost as a share of real M5 price:", "", _md_table(tables["6b_cost_share_of_price"], "{:,.3f}"), "",
        "## 7. Experiments", "", _md_table(tables["7_experiments"].fillna("-")), "",
        "### By market", "", _md_table(tables["7_experiments_by_market"][["Experiment", "Market", "Achieved fill", "Required fill", "Slack (points)", "Lost (cases)"]], "{:,.4f}"), "",
        "### Cases that didn't solve", "", "Each is re-tested with the fill-rate constraint removed: once with all lost cases equally expensive, which finds the fewest the network can lose, and once per market with absolute priority, which finds its best possible fill. No other plan could beat these, so either result is a proof.", "", _md_table(tables["9_cases_that_did_not_solve"].fillna("-"), "{:,.4f}"), "",
        "## 8. Penalty thresholds", "", _md_table(tables["8_penalty_thresholds"]), "",
    ]
    (OUT / "report.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")


def charts(tables, inst):
    _style()
    figures = OUT / "figures"
    figures.mkdir(exist_ok=True)
    capacity = tables["3_capacity_by_plant_day"]
    fig, ax = plt.subplots(figsize=(10, 3.8))
    for i, plant in enumerate(inst.plants):
        part = capacity[capacity["Plant"] == plant]
        ax.plot(part["Day"], part["Utilization"] * 100, color=COLORS[i], linestyle=STYLES[i], marker="o", markersize=4, linewidth=1.6, label=plant)
    ax.axhline(100, color=BASE, linewidth=1)
    ax.set_xticks(inst.periods)
    ax.set_ylim(0, 110)
    ax.set_xlabel("Day")
    ax.set_ylabel("Line hours used (%)")
    ax.legend(loc="upper left")
    ax.set_title("Plants have spare capacity until the end-of-horizon stock build")
    fig.tight_layout()
    fig.savefig(figures / "capacity_utilization.png", bbox_inches="tight")
    plt.close(fig)

    margins = tables["6_cost_margins"].copy()
    margins["Label"] = margins["Market"] + " " + margins["Family"]
    fig, ax = plt.subplots(figsize=(10, 4.2))
    positions = range(len(margins))
    ax.bar([p - 0.2 for p in positions], margins["Penalty for a lost case"], width=0.38, color=COLORS[1], label="Penalty for a lost case")
    ax.bar([p + 0.2 for p in positions], margins["Highest actual cost to serve one more case"], width=0.38, color=COLORS[0], hatch="///", edgecolor="#fcfcfb", label="Highest actual cost to serve one more case")
    ax.set_xticks(list(positions), margins["Label"], rotation=30, ha="right")
    ax.set_ylabel("CU per case")
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper right")
    ax.set_title("Losing a case costs far more than serving one")
    fig.tight_layout()
    fig.savefig(figures / "penalty_vs_cost_to_serve.png", bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    main()
