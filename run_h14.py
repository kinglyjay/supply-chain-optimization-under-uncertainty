"""The 14-day case: the project rerun with a 14-day planning horizon, compared with the 21-day baseline.

    python run_h14.py            all tasks; 7-9 re-check the CPLEX results saved by run_h14_cplex.py

Owner's plan (2026-11-09): once the whole model is built, every layer is rerun on 14 and 21 days. Defaults
H1-H4 (decisions.md, provisional): the first 14 days of the same data and scenarios; the same physical
network (line hours, docks, storage, opening stock, ending-stock targets); ending stock at day 14; results in
results/h14/. Task 1 = the data and scenarios on 14 days; Task 2 = the Layer 1 LP. Exits 1 if any check fails.
"""
import argparse
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402

from northstar.data import generate, validate  # noqa: E402
from northstar.lp import data as lp_data, model, results, solver, validation  # noqa: E402
from northstar.lp.validation import Check  # noqa: E402
from northstar.stochastic import scenarios as sc  # noqa: E402

H14 = 14
OUT = ROOT / "results" / "h14"


def csv(frame, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, lineterminator="\n")


def task1(config, checks):
    """The data and scenarios cut to 14 days: what changes, and checks that nothing else does."""
    add = lambda name, passed, detail="": checks.append(Check("Task 1 (14-day data)", name, bool(passed), str(detail)))
    t = validate.load_tables(ROOT / config["paths"]["final_dir"])
    inst21 = lp_data.load_instance(ROOT, config)
    inst14 = lp_data.truncate(inst21, H14)
    ds = t["demand_scenarios"]
    scen = sc.load_scenarios(ROOT, config)
    rows = []
    for k in inst21.markets:
        for f in inst21.families:
            d21 = sum(inst21.demand[k, f, d] for d in inst21.periods)
            d14 = sum(inst14.demand[k, f, d] for d in inst14.periods)
            rows.append({"Market": k, "Family": f, "Demand 21 days": d21, "Demand 14 days": d14, "Daily mean 21": d21 / 21, "Daily mean 14": d14 / 14, "Daily mean change": (d14 / 14) / (d21 / 21) - 1})
    by = pd.DataFrame(rows)
    csv(by, OUT / "data" / "demand_by_market_family.csv")
    tot21, tot14 = by["Demand 21 days"].sum(), by["Demand 14 days"].sum()
    sigma = ds.groupby("day")["error_sigma_log"].mean()
    opening = sum(inst21.initial_inventory.values()) + sum(inst21.initial_pipeline.values())
    hours_need = lambda inst: sum(min(inst.hours_per_case[p, f] for p in inst.plants) * inst.demand[k, f, d] for (k, f, d) in inst.demand)
    cap = lambda inst: sum(inst.line_hours[p] for p in inst.plants) * inst.horizon
    outs = [s.outage for s in scen if s.outage]
    scen_tot = [sum(v for (k, f, d), v in s.demand.items() if d <= H14) for s in scen]
    summary = pd.DataFrame([
        {"Measure": "Planning days", "21-day case": 21, "14-day case": H14},
        {"Measure": "Total forecast demand (cases)", "21-day case": tot21, "14-day case": tot14},
        {"Measure": "Mean daily demand (cases)", "21-day case": tot21 / 21, "14-day case": tot14 / H14},
        {"Measure": "Forecast error spread at the last day / day 1", "21-day case": sigma.loc[21] / sigma.loc[1], "14-day case": sigma.loc[H14] / sigma.loc[1]},
        {"Measure": "Opening stock and pipeline, days of mean demand", "21-day case": opening / (tot21 / 21), "14-day case": opening / (tot14 / H14)},
        {"Measure": "Opening stock and pipeline, share of horizon demand", "21-day case": opening / tot21, "14-day case": opening / tot14},
        {"Measure": "Line hours available / hours needed (capacity cover)", "21-day case": cap(inst21) / hours_need(inst21), "14-day case": cap(inst14) / hours_need(inst14)},
        {"Measure": "Ending-stock targets (cases)", "21-day case": sum(inst21.ending_stock.values()), "14-day case": sum(inst14.ending_stock.values())},
        {"Measure": "Ending-stock targets, share of horizon demand", "21-day case": sum(inst21.ending_stock.values()) / tot21, "14-day case": sum(inst14.ending_stock.values()) / tot14},
        {"Measure": "Scenarios with an outage inside the horizon", "21-day case": len(outs), "14-day case": sum(1 for o in outs if o.end <= H14)},
        {"Measure": "Scenario total demand: lowest / forecast", "21-day case": min(sum(s.demand.values()) for s in scen) / tot21, "14-day case": min(scen_tot) / tot14},
        {"Measure": "Scenario total demand: highest / forecast", "21-day case": max(sum(s.demand.values()) for s in scen) / tot21, "14-day case": max(scen_tot) / tot14},
    ])
    csv(summary, OUT / "data" / "summary_14_vs_21.csv")
    add("the 14-day demand is exactly the first 14 days of the 21-day demand", all(abs(inst14.demand[k] - inst21.demand[k]) < 1e-12 for k in inst14.demand) and len(inst14.demand) == len(inst21.markets) * len(inst21.families) * H14)
    add("physical network unchanged (line hours, docks, storage, opening stock, ending-stock targets) (H2)",
        inst14.line_hours == inst21.line_hours and inst14.dock == inst21.dock and inst14.storage == inst21.storage and inst14.initial_inventory == inst21.initial_inventory and inst14.ending_stock == inst21.ending_stock)
    add("opening pipeline keeps only arrivals within 14 days", all(k[2] <= H14 for k in inst14.initial_pipeline))
    add("all 6 outages lie inside the first 14 days, so every outage scenario is kept", len(outs) == 6 and all(o.end <= H14 for o in outs), str([(o.plant, o.start, o.end) for o in outs]))
    add("scenario probabilities still sum to 1", abs(sum(s.probability for s in scen) - 1) < 1e-12)
    add("forecast error spread still grows every day over the 14 days", all(sigma.loc[1:H14].diff().dropna() > 0), f"{sigma.loc[H14] / sigma.loc[1]:.4f}")
    print(summary.to_string(index=False), flush=True)
    return inst21, inst14


def solve_case(inst, label, checks, group, folder):
    m = model.build_model(inst)
    r = solver.solve(m)
    if not r.is_optimal:
        checks.append(Check(group, f"{label}: solved to optimality", False, r.status))
        return None, r
    ipm = solver.solve(model.build_model(inst), method="ipm")
    sol = results.extract(m, inst, r)
    cs = validation.validate_solution(inst, sol, cross_check_objective=ipm.objective)
    bad = [c for c in cs if not c.passed]
    checks.append(Check(group, f"{label}: every independent LP check passes ({len(cs)} checks)", not bad, f"{len(bad)} failed" + (f", first: {bad[0].name}" if bad else "")))
    results.write_tables(sol, folder)
    return sol, r


def metrics(inst, sol, r):
    T, P = inst.periods, inst.plants
    prod = sol.production
    hours = prod.groupby(["node_id", "day"])["line_hours"].sum()
    util = {p: float(sum(hours.get((p, t), 0.0) for t in T) / (inst.line_hours[p] * len(T))) for p in P}
    full = sum(1 for p in P for t in T if hours.get((p, t), 0.0) >= inst.line_hours[p] - 1e-6)
    demand = sum(inst.demand.values())
    lost = float(sol.shortages["shortage"].sum())
    c = sol.costs
    return {"Objective": r.objective, "Production": c["production"], "Holding": c["holding"], "Transport": c["transport"], "Shortage": c["shortage"], "Overtime": c["overtime"],
            "Demand (cases)": demand, "Cost per case of demand": r.objective / demand, "Cost per day": r.objective / len(T),
            "Cases produced": float(prod["cases"].sum()), "Produced / demand": float(prod["cases"].sum()) / demand,
            "Fill rate": 1 - lost / demand, "P1 utilization": util.get("P1"), "P2 utilization": util.get("P2"), "Plant-days at full line hours": full,
            "Average stock (cases)": float(sol.inventory.groupby("day")["cases"].sum().mean()), "Seconds": r.seconds}


def task2(config, checks):
    """The Layer 1 LP and its main variants on 14 and 21 days, with the same code and validation."""
    base = lp_data.base_options(config)
    variants = {"base": {}, "no_ending_stock": {"options": replace(base, ending_stock=False)}, "no_truck_cost": {"options": replace(base, trip_cost_share=False)},
                "tight_c150": {"tightness": 1.5}, "loose_c200": {"tightness": 2.0}, "realistic_costs": {"preset": "realistic_costs"}}
    rows = []
    for name, spec in variants.items():
        inst21 = lp_data.load_instance(ROOT, config, spec.get("options"), spec.get("tightness"), None, spec.get("preset"))
        for days in (21, H14):
            inst = lp_data.truncate(inst21, days)
            sol, r = solve_case(inst, f"{name}, {days} days", checks, f"Task 2 (LP, {days} days)", OUT / "lp" / f"{name}_{days}d")
            if sol is not None:
                rows.append({"Case": name, "Days": days, **metrics(inst, sol, r)})
                print(f"  {name:16s} {days} days: {r.objective:14,.2f}", flush=True)
    table = pd.DataFrame(rows)
    csv(table, OUT / "lp" / "comparison_14_vs_21.csv")
    b21 = table[(table["Case"] == "base") & (table["Days"] == 21)].iloc[0]
    checks.append(Check("Task 2 (LP, 21 days)", "the 21-day base reproduces the logged baseline 534,614.33", abs(b21["Objective"] - 534614.3314) < 1e-3, f"{b21['Objective']:,.4f}"))
    return table


def run_layer(script, checks, group, extra=()):
    """Run a layer's own runner on 14 days (its --days 14 option), as the 21-day suite runs it. True if it passed."""
    done = subprocess.run([sys.executable, script, "--days", str(H14), *extra], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    log = OUT / "logs" / f"{Path(script).stem}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(done.stdout + done.stderr, encoding="utf-8")
    checks.append(Check(group, f"{script} --days {H14} runs and passes its own checks", done.returncode == 0, f"exit code {done.returncode}; log {log.relative_to(ROOT).as_posix()}"))
    return done.returncode == 0


def task3(checks):
    """Duality and sensitivity on 14 days (run_duality.py --days 14), compared with the 21-day results."""
    g = "Task 3 (duality, 14 days)"
    run_layer("run_duality.py", checks, g)
    a, b = ROOT / "results" / "duality", OUT / "duality"
    ver = pd.read_csv(b / "verification.csv")
    checks.append(Check(g, f"every primal-dual verification passes ({len(ver)} checks: strong duality, signs, complementary slackness)", bool(ver["passed"].all())))
    pc = pd.read_csv(b / "shadow_price_checks.csv")
    checks.append(Check(g, "every non-zero shadow price is confirmed by re-solving", bool(pc["matches"].all()), f"{int(pc['matches'].sum())} of {len(pc)}"))
    terms = pd.read_csv(b / "terms.csv")["CU"].sum()
    lp14 = pd.read_csv(OUT / "lp" / "comparison_14_vs_21.csv").query("Case == 'base' and Days == 14")["Objective"].iloc[0]
    checks.append(Check(g, "the dual objective terms sum to the 14-day LP cost from Task 2", abs(terms - lp14) < 1e-3, f"{terms:,.4f} vs {lp14:,.4f}"))
    env = pd.read_csv(b / "envelope_check.csv")
    checks.append(Check(g, "envelope theorem: -sum of capacity prices = measured slope both ways, each plant",
                        bool(((env["Envelope prediction, -sum"] - env["Measured slope, hours lower"]).abs().max() < 1e-3) and ((env["Envelope prediction, -sum"] - env["Measured slope, hours higher"]).abs().max() < 1e-3))))
    rows = []
    for days, d in ((21, a), (H14, b)):
        sm = pd.read_csv(d / "shadow_summary.csv").set_index("Constraint")
        ca = pd.read_csv(d / "causes.csv").set_index("Case")
        tor = pd.read_csv(d / "sensitivity_plus_minus_10.csv").set_index("Parameter")
        op = pd.read_csv(d / "opening_stock.csv").set_index("DC opening stock multiplier")
        base = ca.loc["Base", "Total cost"]
        rows.append({"Days": days, "LP cost": base,
                     "Capacity rows priced": int(sm.loc["Plant capacity", "Non-zero price"]), "Sum of capacity prices": sm.loc["Plant capacity", "Sum of prices (CU)"],
                     "Where capacity is priced": ca.loc["Base", "Where"], "Capacity prices without ending-stock rule": ca.loc["Without the ending-stock rule", "Sum of capacity prices"],
                     "Ending-stock rows priced": int(sm.loc["Ending stock", "Non-zero price"]), "Sum of ending-stock prices": sm.loc["Ending stock", "Sum of prices (CU)"],
                     "Dock rows priced": int(sm.loc["Dock", "Non-zero price"]),
                     "Cost +% if capacity -10%": tor.loc["Production capacity (all plants)", "minus_10"], "Cost +% if holding +10%": tor.loc["Holding costs", "plus_10"],
                     "Cost +% if transport +10%": tor.loc["Transportation costs", "plus_10"], "Cost +% if demand +10%": tor.loc["Demand levels", "plus_10"],
                     "Cost +% with DC opening stock x 0.25": op.loc[0.25, "Change from base %"], "Cost +% with DC opening stock x 0.75": op.loc[0.75, "Change from base %"]})
    table = pd.DataFrame(rows)
    csv(table, OUT / "duality" / "comparison_14_vs_21.csv")
    r21, r14 = table.iloc[0], table.iloc[1]
    checks.append(Check(g, "without the ending-stock rule no plant hour is priced on 14 days either (the bottleneck comes from the end-of-plan rule)", r14["Capacity prices without ending-stock rule"] < 1e-9 and r21["Capacity prices without ending-stock rule"] < 1e-9))
    print(table.T.to_string(header=False), flush=True)
    return table


def task4(checks):
    """Revised simplex benchmark on 14 days (run_simplex.py --days 14): the complete LP is the 14-day one."""
    g = "Task 4 (revised simplex, 14 days)"
    run_layer("run_simplex.py", checks, g)
    a, b = pd.read_csv(ROOT / "results" / "simplex" / "benchmark.csv"), pd.read_csv(OUT / "simplex" / "benchmark.csv")
    ver = pd.read_csv(OUT / "simplex" / "verification.csv")
    checks.append(Check(g, f"every optimality and feasibility check passes ({len(ver)} checks, revised simplex and MATLAB)", bool(ver["passed"].all())))
    for case in dict.fromkeys(b["Case"]):
        part = b[b["Case"] == case]
        spread = part["Objective"].max() - part["Objective"].min()
        checks.append(Check(g, f"{case}: all {len(part)} solvers reach the same cost", spread <= 1e-6 * max(1.0, abs(part["Objective"].max())), f"{part['Objective'].iloc[0]:,.6f}, spread {spread:.2e}"))
    cmp_ = pd.read_csv(OUT / "simplex" / "comparison.csv")
    checks.append(Check(g, "revised simplex gives the same plan as HiGHS and MATLAB (no variable differs)", int(cmp_["Variables that differ"].sum()) == 0))
    med = lambda t: t[(t["Case"] == "medium") & (t["Solver"].str.startswith("Revised"))]["Objective"].iloc[0]
    checks.append(Check(g, "medium (first 7 days) is identical on both horizons, as it should be", abs(med(a) - med(b)) < 1e-6, f"{med(b):,.6f}"))
    full14 = b[(b["Case"] == "full") & b["Solver"].str.startswith("Revised")]["Objective"].iloc[0]
    lp14 = pd.read_csv(OUT / "lp" / "comparison_14_vs_21.csv").query("Case == 'base' and Days == 14")["Objective"].iloc[0]
    checks.append(Check(g, "the complete 14-day LP by revised simplex equals Task 2's 14-day LP", abs(full14 - lp14) < 1e-3, f"{full14:,.4f}"))
    rows = []
    for days, t in ((21, a), (H14, b)):
        for r in t.to_dict("records"):
            rows.append({"Days": days, "Case": r["Case"], "Rows": r["Rows"], "Variables": r["Variables"], "Solver": r["Solver"], "Objective": r["Objective"], "Iterations": r.get("Iterations"), "Median seconds": r["Median seconds"]})
    table = pd.DataFrame(rows)
    csv(table, OUT / "simplex" / "comparison_14_vs_21.csv")
    print(table[table["Case"] == "full"].to_string(index=False), flush=True)
    return table


def _all_pass(path):
    t = pd.read_csv(path)
    return bool(t["passed"].astype(bool).all()), f"{int(t['passed'].astype(bool).sum())} of {len(t)}"


def task5(checks):
    """Layer 4 lot-sizing MILP on 14 days (run_milp.py --days 14), compared with 21 days."""
    g = "Task 5 (lot-sizing MILP, 14 days)"
    run_layer("run_milp.py", checks, g)
    ok, detail = _all_pass(OUT / "milp" / "checks_all.csv")
    checks.append(Check(g, "every plan passes its independent checks, and every base-case model is proved optimal", ok, detail))
    blk = pd.read_csv(OUT / "milp" / "block_off_check.csv")
    checks.append(Check(g, "with setups or changeovers made free, both MILPs give back the 14-day LP", bool((blk["Match"] == "Yes").all())))
    rows = []
    for days, d in ((21, ROOT / "results" / "milp"), (H14, OUT / "milp")):
        t = pd.read_csv(d / "comparison_all_cases.csv")
        for case in dict.fromkeys(t["Case"]):
            part = t[t["Case"] == case].set_index("Model")
            lp = part.loc["Continuous LP", "objective"]
            rows.append({"Case": case, "Days": days, "LP": lp, "4a (setups)": part.loc["4a MILP: setups", "objective"], "4b (changeovers)": part.loc["4b MILP: changeovers", "objective"],
                         "4a above LP": part.loc["4a MILP: setups", "objective"] / lp - 1, "4b above LP": part.loc["4b MILP: changeovers", "objective"] / lp - 1,
                         "Setups (4a)": int(part.loc["4a MILP: setups", "paid_setups"]), "Changeovers (4b)": int(part.loc["4b MILP: changeovers", "changeovers"]),
                         "Changeovers per day (4b)": part.loc["4b MILP: changeovers", "changeovers"] / days,
                         "4a seconds": part.loc["4a MILP: setups", "seconds"], "4b seconds": part.loc["4b MILP: changeovers", "seconds"]})
    table = pd.DataFrame(rows)
    csv(table, OUT / "milp" / "comparison_14_vs_21.csv")
    b14 = table[(table["Case"] == "Base, C = 1.75") & (table["Days"] == H14)].iloc[0]
    checks.append(Check(g, "on 14 days, 4b costs no less than the LP and 4a no less than 4b (base case)", b14["LP"] <= b14["4b (changeovers)"] + 1e-6 <= b14["4a (setups)"] + 2e-6, f"LP {b14['LP']:,.2f}, 4b {b14['4b (changeovers)']:,.2f}, 4a {b14['4a (setups)']:,.2f}"))
    print(table.to_string(index=False), flush=True)
    return table


def task_w5(checks):
    """The Week 5 siloed baseline on 14 days (run_baseline.py --days 14), against the 14-day LP and 4b."""
    g = "Week 5 baseline (14 days)"
    run_layer("run_baseline.py", checks, g)
    c = pd.read_csv(OUT / "baseline" / "checks_all.csv")
    phys = c[c["kind"] == "physical rule"]
    checks.append(Check(g, "every physical rule holds in every baseline plan (outcome checks are reported, not enforced)", bool(phys["passed"].all()), f"{int(phys['passed'].sum())} of {len(phys)}"))
    rows = []
    for days, d in ((21, ROOT / "results" / "baseline"), (H14, OUT / "baseline")):
        t = pd.read_csv(d / "comparison.csv")
        for r in t.to_dict("records"):
            rows.append({"Case": r["Case"], "Days": days, "Baseline (per-case)": r["Per-case cost"], "Baseline (whole-truck)": r["Whole-truck cost"], "LP": r["LP"], "4b MILP": r["4b MILP"],
                         "Baseline above 4b": r["Baseline above 4b (per-case)"], "Holding": r["cost_holding"], "Holding share": r["cost_holding"] / r["Per-case cost"],
                         "Changeovers": r["changeovers"], "Lost cases": r["lost_sales_cases"], "Lowest market fill": r["Lowest market fill"],
                         "Ending shortfall (cases)": r["Ending shortfall vs targets (cases)"]})
    table = pd.DataFrame(rows)
    csv(table, OUT / "baseline" / "comparison_14_vs_21.csv")
    b = table[(table["Days"] == H14)]
    checks.append(Check(g, "the siloed baseline costs more than 4b on every 14-day dataset", bool((b["Baseline (per-case)"] > b["4b MILP"]).all())))
    print(table.to_string(index=False), flush=True)
    return table


def task10(checks):
    """Task 10's dynamic program on 14 days (run_dp.py --days 14), compared with 21 days. The scalability sweep already has 7/14/21 days."""
    g = "Task 10 (dynamic programming, 14 days)"
    run_layer("run_dp.py", checks, g)
    ok, detail = _all_pass(OUT / "dp" / "checks_all.csv")
    checks.append(Check(g, "DP = MILP with known demand, (s, S) structure and every other DP check hold", ok, detail))
    rows = []
    for days, d in ((21, ROOT / "results" / "dp"), (H14, OUT / "dp")):
        cmp_ = pd.read_csv(d / "comparison.csv").set_index("Case")
        st = pd.read_csv(d / "policy_structure.csv")
        sto = st[st["Demand"] == "Stochastic"]
        dp_e, mean_e = cmp_.loc["Stochastic: DP policy (exact expectation)", "Expected cost"], cmp_.loc["Stochastic: mean-demand MILP plan, fixed (exact expectation)", "Expected cost"]
        rows.append({"Days": days, "Deterministic DP": cmp_.loc["Deterministic: DP", "Expected cost"], "Deterministic MILP": cmp_.loc["Deterministic: MILP (Wagner-Whitin with lost sales)", "Expected cost"],
                     "Orders": int(cmp_.loc["Deterministic: DP", "Orders"]), "Stochastic DP policy": dp_e, "Fixed mean-demand plan": mean_e, "Fixed plan costs more by (as in dynamic_programming.md)": mean_e / dp_e - 1,
                     "s range": f"{sto['s'].min():,.0f}-{sto['s'].max():,.0f}", "S range": f"{sto['S'].min():,.0f}-{sto['S'].max():,.0f}", "Median S - s": float((sto["S"] - sto["s"]).median()),
                     "Days with (s, S) structure": f"{int((sto['violations'] == 0).sum())} of {len(sto)}"})
    table = pd.DataFrame(rows)
    csv(table, OUT / "dp" / "comparison_14_vs_21.csv")
    print(table.T.to_string(header=False), flush=True)
    return table


def task6(checks, solve=False):
    """Layer 5 integrated MILP on 14 days (run_integrated.py --days 14 [--solve]): re-checks the saved 14-day plans."""
    g = "Task 6 (integrated MILP, 14 days)"
    run_layer("run_integrated.py", checks, g, ["--solve"] if solve else [])
    ok, detail = _all_pass(OUT / "integrated" / "checks_all.csv")
    checks.append(Check(g, "every saved plan passes the independent checks; the integrated plan is no worse than any other complete plan", ok, detail))
    rows = []
    for days, d in ((21, ROOT / "results" / "integrated"), (H14, OUT / "integrated")):
        t = pd.read_csv(d / "comparison.csv").set_index("Plan")
        perf = pd.read_csv(d / "solver_performance.csv").set_index("Plan")
        integ = t.loc["Integrated model (Stage C)"]
        row = {"Days": days, "LP": t.loc["Continuous LP", "objective"], "4b MILP": t.loc["4b MILP: changeovers", "objective"]}
        for plan in ("Plan first, truck afterwards (Stage B)", "4b plan, then workers and trucks", "Integrated model (Stage C)"):
            row[plan] = t.loc[plan, "objective"]
            row[f"{plan}: gap"] = perf.loc[plan, "Gap"]
        row["Integrated below plan-then-truck"] = 1 - integ["objective"] / t.loc["Plan first, truck afterwards (Stage B)", "objective"]
        row["Integrated above 4b (adds labor and whole trucks)"] = integ["objective"] / t.loc["4b MILP: changeovers", "objective"] - 1
        for k in ("cost_production", "cost_transport", "cost_holding", "cost_labor", "cost_trips", "cost_premium", "cost_setup_or_changeover", "changeovers", "lost_sales_cases", "average_stock_cases"):
            row[f"Integrated: {k}"] = integ[k]
        row["Integrated cost per day"] = integ["objective"] / days
        rows.append(row)
    table = pd.DataFrame(rows)
    csv(table, OUT / "integrated" / "comparison_14_vs_21.csv")
    print(table.T.to_string(header=False), flush=True)
    return table


def task_at1(checks, solve=False):
    """Additional Task 1 (late delivery) on 14 days (run_late_delivery.py --days 14 [--solve])."""
    g = "Additional Task 1 (late delivery, 14 days)"
    run_layer("run_late_delivery.py", checks, g, ["--solve"] if solve else [])
    ok, detail = _all_pass(OUT / "late_delivery" / "checks_all.csv")
    checks.append(Check(g, "every plan with late delivery passes the independent checks", ok, detail))
    reg = pd.read_csv(OUT / "late_delivery" / "regression.csv")
    off = reg[reg["Late delivery switched off"].notna()]
    checks.append(Check(g, "with late delivery switched off, the 14-day LP and 4b reproduce Tasks 2 and 5 exactly", bool((off["Same"] == "Yes").all())))
    rec = pd.read_csv(OUT / "late_delivery" / "cost_reconciliation.csv")
    checks.append(Check(g, "every plan's cost parts add up to its objective", bool(rec["Reconciles"].astype(bool).all())))
    rows = []
    for days, d in ((21, ROOT / "results" / "late_delivery"), (H14, OUT / "late_delivery")):
        for r in pd.read_csv(d / "base_case.csv").to_dict("records"):
            rows.append({"Days": days, "Plan": r["Plan"], "Objective": r["Total objective"], "Late off": r.get("Existing objective (late off)"), "Change": r.get("Change"),
                         "On-time fill": r["On-time fill rate"], "Eventual fill": r["Eventual fill rate"], "Late cases": r["Late cases"], "Lost": r["Lost"],
                         "Late penalty": r["Total late-delivery penalty"], "Expected churn": r["Total expected churn cost"]})
    table = pd.DataFrame(rows)
    csv(table, OUT / "late_delivery" / "comparison_14_vs_21.csv")
    print(table.to_string(index=False), flush=True)
    return table


def task789(checks, which):
    """Tasks 7-9 were solved on CPLEX (run_h14_cplex.py); here their saved 14-day results are re-checked without CPLEX."""
    spec = {"7": ("run_stochastic.py", "Task 7 (stochastic, 14 days)", OUT / "stochastic" / "checks_all.csv"),
            "8": ("run_cvar.py", "Task 8 (CVaR, 14 days)", OUT / "cvar" / "checks_all.csv"),
            "9": ("run_rolling.py", "Task 9 (rolling horizon, 14 days)", OUT / "rolling" / "checks_all.csv")}
    script, g, path = spec[which]
    run_layer(script, checks, g)
    ok, detail = _all_pass(path)
    checks.append(Check(g, "the saved CPLEX results pass every independent re-check on this machine", ok, detail))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="1,2,3,4,5,w5,6,at1,7,8,9,10", help="comma-separated: 1,2,3,4,5,w5 (Week 5 baseline),6,at1,7,8,9,10 (7-9 re-check saved CPLEX results)")
    ap.add_argument("--solve", action="store_true", help="also re-solve Task 6 and Additional Task 1 (about an hour each); otherwise their saved plans are re-checked")
    args = ap.parse_args()
    tasks = {x.strip().lower() for x in args.tasks.split(",")}
    config = generate.load_config(ROOT)
    checks = []
    if "1" in tasks:
        print("Task 1: data and scenarios on 14 days", flush=True)
        task1(config, checks)
    if "2" in tasks:
        print("Task 2: Layer 1 LP on 14 and 21 days", flush=True)
        t = task2(config, checks)
        cols = ["Case", "Days", "Objective", "Cost per case of demand", "Cost per day", "Production", "Holding", "Transport", "Produced / demand", "Fill rate", "P1 utilization", "P2 utilization", "Plant-days at full line hours"]
        print(t[cols].to_string(index=False), flush=True)
    if "3" in tasks:
        print("Task 3: duality and sensitivity on 14 days", flush=True)
        task3(checks)
    if "4" in tasks:
        print("Task 4: revised simplex on 14 days", flush=True)
        task4(checks)
    if "5" in tasks:
        print("Task 5: lot-sizing MILP on 14 days", flush=True)
        task5(checks)
    if "w5" in tasks:
        print("Week 5: siloed baseline on 14 days", flush=True)
        task_w5(checks)
    if "6" in tasks:
        print("Task 6: integrated MILP on 14 days", flush=True)
        task6(checks, args.solve)
    if "at1" in tasks:
        print("Additional Task 1: late delivery on 14 days", flush=True)
        task_at1(checks, args.solve)
    for t in ("7", "8", "9"):
        if t in tasks:
            print(f"Task {t}: re-check the saved 14-day CPLEX results", flush=True)
            task789(checks, t)
    if "10" in tasks:
        print("Task 10: dynamic programming on 14 days", flush=True)
        task10(checks)
    frame = pd.DataFrame([{"group": c.group, "check": c.name, "passed": c.passed, "detail": c.detail} for c in checks])
    old_path = OUT / "checks_all.csv"
    if old_path.exists():  # keep the checks of tasks not re-run this time
        old = pd.read_csv(old_path)
        task_of = lambda grp: grp.split(" (")[0]
        rerun = {task_of(x) for x in frame["group"]}
        frame = pd.concat([old[~old["group"].map(task_of).isin(rerun)], frame], ignore_index=True)
        frame["passed"] = frame["passed"].astype(bool)
        frame = frame.sort_values("group", kind="stable", key=lambda c: c.map(lambda x: int(x.split()[1]) if x.split()[1].isdigit() else 99)).reset_index(drop=True)
    csv(frame, old_path)
    failed = frame[~frame["passed"]]
    print(f"Checks: {len(frame) - len(failed)} of {len(frame)} passed", flush=True)
    for r in failed.itertuples():
        print(f"  FAIL {r.group}: {r.check} ({r.detail})")
    sys.exit(1 if len(failed) else 0)


if __name__ == "__main__":
    main()
