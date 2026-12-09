"""Task 10 Part A: dynamic programming for one DC and one product family. See docs/dynamic_programming.md.

    python run_dp.py

Node: DC Central (D2), Food (F1), supplying Dallas, Houston and Milwaukee (its markets in the siloed network).
Data from the project: K = one P2-D2 truck trip; c = P2's unit cost + handling; h = D2's holding cost;
pi = the demand-weighted lost-sale price of those markets; order limit = D2's dock; storage = D2's limit.
Demand: deterministic (the forecast) and stochastic (the 30 scenarios as equally likely daily values).
Writes results/dp/. Exits 1 if any check fails.
--days 14: the 14-day case (H1-H4), the same node over days 1-14; results in results/h14/dp.
"""
import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from northstar.data import generate, validate  # noqa: E402
from northstar.data.report import COLORS, INK  # noqa: E402
from northstar.dp import milp, model as dp  # noqa: E402
from northstar.lp import data as lp_data  # noqa: E402
from northstar.lp.validation import Check  # noqa: E402
from northstar.milp.reporting import _style  # noqa: E402
from northstar.stochastic import scenarios as sc  # noqa: E402

DC, FAMILY, PLANT, DELTA = "D2", "F1", "P2", 10.0
OUT = ROOT / "results" / "dp"
DAYS = 21


def node_data(config):
    inst = lp_data.truncate(lp_data.load_instance(ROOT, config), DAYS)
    t = validate.load_tables(ROOT / config["paths"]["final_dir"])
    lanes = t["lanes"].set_index("lane_id")
    markets = [a.split("-")[1] for a in lanes.index if a.startswith(DC + "-") and int(lanes.loc[a, "lead_time_days"]) == 1]
    scen = sc.load_scenarios(ROOT, config)
    forecast = [sum(inst.demand[k, FAMILY, d] for k in markets) for d in inst.periods]
    paths = [[sum(s.demand[k, FAMILY, d] for k in markets) for d in inst.periods] for s in scen]
    weights = {k: sum(inst.demand[k, FAMILY, d] for d in inst.periods) for k in markets}
    pi = sum(weights[k] * inst.shortage_penalty[k, FAMILY] for k in markets) / sum(weights.values())
    lane = f"{PLANT}-{DC}"
    params = {"K": float(lanes.loc[lane, "cost_per_trip"]), "c": inst.unit_cost[PLANT, FAMILY] + float(lanes.loc[lane, "cost_per_case"]),
              "h": inst.holding_cost[DC, FAMILY], "pi": pi, "i_max": inst.storage[DC], "q_max": inst.dock[DC], "i0": inst.initial_inventory[DC, FAMILY]}
    return markets, forecast, paths, params


def to_grid(x, delta):
    return round(x / delta) * delta


def make_problem(params, demand, delta):
    i_max = np.floor(params["i_max"] / delta) * delta
    q_max = np.floor(params["q_max"] / delta) * delta
    return dp.NodeProblem(params["K"], params["c"], params["h"], params["pi"], delta, i_max, q_max, to_grid(params["i0"], delta), demand)


def main():
    global OUT, DAYS
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=21, choices=[14, 21])
    DAYS = ap.parse_args().days
    if DAYS != 21:
        OUT = ROOT / "results" / "h14" / "dp"
    config = generate.load_config(ROOT)
    OUT.mkdir(parents=True, exist_ok=True)
    checks = []
    add = lambda group, name, passed, detail="": checks.append(Check(group, name, bool(passed), str(detail)))
    markets, forecast, paths, params = node_data(config)
    print(f"Node {DC} / {FAMILY}, markets {markets}; K {params['K']:.2f}, c {params['c']:.4f}, h {params['h']:.4f}, pi {params['pi']:.4f}, "
          f"order limit {params['q_max']:.0f}, storage {params['i_max']:.0f}, opening {params['i0']:.1f}", flush=True)

    # Deterministic: DP and MILP on the same grid-rounded forecast.
    det = [to_grid(d, DELTA) for d in forecast]
    p_det = make_problem(params, [[(d, 1.0)] for d in det], DELTA)
    t0 = time.perf_counter()
    r_det = dp.solve(p_det)
    dp_seconds = time.perf_counter() - t0
    rm, orders_mip, _ = milp.solve(p_det, det)
    add("DP vs MILP", "deterministic DP cost = MILP cost (identical assumptions)", abs(r_det.expected_cost - rm.objective) <= 1e-6 * max(1, rm.objective), f"DP {r_det.expected_cost:,.4f}, MILP {rm.objective:,.4f}")
    add("DP vs MILP", "the MILP's order plan, evaluated with the DP's arithmetic, costs the same", abs(dp.evaluate_plan(p_det, orders_mip) - rm.objective) <= 1e-4, "")
    add("DP vs MILP", "MILP solved to optimality", rm.is_optimal, rm.status)

    # Stochastic: 30 equally likely values per day (from the scenarios).
    stoch = [[(to_grid(path[d], DELTA), 1.0 / len(paths)) for path in paths] for d in range(len(forecast))]
    p_sto = make_problem(params, stoch, DELTA)
    t0 = time.perf_counter()
    r_sto = dp.solve(p_sto)
    sto_seconds = time.perf_counter() - t0
    mean = [to_grid(sum(v for v, _ in day) / len(day), DELTA) for day in stoch]
    rm_ev, orders_ev, _ = milp.solve(make_problem(params, [[(d, 1.0)] for d in mean], DELTA), mean)
    ev_plan_cost = dp.evaluate_plan(p_sto, orders_ev)
    add("Stochastic", "DP expected cost <= the mean-demand MILP plan's expected cost (the DP policy can always copy the plan)", r_sto.expected_cost <= ev_plan_cost + 1e-6,
        f"DP {r_sto.expected_cost:,.2f}, plan {ev_plan_cost:,.2f}")
    grid_paths = [[to_grid(x, DELTA) for x in path] for path in paths]
    sim_dp = dp.simulate(p_sto, r_sto, grid_paths)
    sim_plan = dp.simulate_plan(p_sto, orders_ev, grid_paths)
    coarse = dp.solve(make_problem(params, [[(to_grid(v, 2 * DELTA), pr) for v, pr in day] for day in stoch], 2 * DELTA))
    add("Stochastic", "a grid twice as coarse changes the expected cost by under 1%", abs(coarse.expected_cost - r_sto.expected_cost) <= 0.01 * r_sto.expected_cost,
        f"step {DELTA:g}: {r_sto.expected_cost:,.2f}; step {2 * DELTA:g}: {coarse.expected_cost:,.2f}")

    # (s, S) structure.
    rows = []
    for label, p, r in (("Deterministic", p_det, r_det), ("Stochastic", p_sto, r_sto)):
        for row in dp.policy_structure(r, p):
            rows.append({"Demand": label, **row})
    structure = pd.DataFrame(rows)
    sto_rows = structure[structure["Demand"] == "Stochastic"]
    days_ok = int((sto_rows["violations"] == 0).sum())
    add("Policy", f"stochastic policy is (s, S)-type on every day (order only below s, up to S or the order limit)", days_ok == len(sto_rows), f"{days_ok} of {len(sto_rows)} days")

    stock, dp_orders = p_det.i0, 0  # follow the DP's optimal decisions along the forecast to count its orders
    for t, d in enumerate(det):
        y = float(r_det.order_up_to[t, int(round(stock / DELTA))])
        dp_orders += y > stock + 1e-9
        stock = to_grid(max(y - d, 0.0), DELTA)
    comparison = pd.DataFrame([
        {"Case": "Deterministic: DP", "Expected cost": r_det.expected_cost, "Seconds": dp_seconds, "Orders": dp_orders},
        {"Case": "Deterministic: MILP (Wagner-Whitin with lost sales)", "Expected cost": rm.objective, "Seconds": rm.seconds, "Orders": int(sum(1 for x in orders_mip if x > 1e-6))},
        {"Case": "Stochastic: DP policy (exact expectation)", "Expected cost": r_sto.expected_cost, "Seconds": sto_seconds, "Orders": None},
        {"Case": "Stochastic: mean-demand MILP plan, fixed (exact expectation)", "Expected cost": ev_plan_cost, "Seconds": rm_ev.seconds, "Orders": int(sum(1 for x in orders_ev if x > 1e-6))},
        {"Case": "Stochastic: DP policy on the 30 scenario paths (average)", "Expected cost": float(np.mean(sim_dp)), "Seconds": None, "Orders": None},
        {"Case": "Stochastic: mean-demand plan on the 30 scenario paths (average)", "Expected cost": float(np.mean(sim_plan)), "Seconds": None, "Orders": None},
    ])
    comparison.to_csv(OUT / "comparison.csv", index=False, lineterminator="\n")
    structure.to_csv(OUT / "policy_structure.csv", index=False, lineterminator="\n")
    pd.DataFrame([{"Parameter": k, "Value": v} for k, v in {**params, "markets": " ".join(markets), "grid step": DELTA, "days": len(forecast), "scenarios": len(paths)}.items()]).to_csv(OUT / "parameters.csv", index=False, lineterminator="\n")
    pd.DataFrame({"day": range(1, len(det) + 1), "forecast": forecast, "demand used (grid)": det, "MILP order": orders_mip, "mean-demand plan order": orders_ev,
                  "DP S (stochastic)": sto_rows["S"].to_numpy(), "DP s (stochastic)": sto_rows["s"].to_numpy()}).to_csv(OUT / "plans.csv", index=False, lineterminator="\n")

    # Figures.
    _style()
    fig, ax = plt.subplots(figsize=(9.5, 3.8))
    days = sto_rows["day"]
    ax.step(days, sto_rows["S"], where="mid", color=COLORS[0], linewidth=2, label="S (order up to)")
    ax.step(days, sto_rows["s"], where="mid", color=COLORS[1], linewidth=2, label="s (reorder below)")
    ax.plot(days, [d for d in mean], color=INK, linestyle=":", label="Mean daily demand")
    ax.set_xlabel("Day")
    ax.set_ylabel("Cases")
    ax.set_title(f"Optimal (s, S) policy by day, {DC} / {FAMILY} (stochastic demand)")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "s_S_policy.png", bbox_inches="tight")
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(9.5, 3.8))
    T = len(sto_rows)  # day 1, the middle and the second-to-last day (1, 10, 20 on 21 days)
    for t, col in ((0, COLORS[0]), (T // 2 - 1, COLORS[1]), (T - 2, COLORS[2])):
        ax.plot(r_sto.grid, r_sto.order_up_to[t], color=col, label=f"day {t + 1}")
    ax.plot(r_sto.grid, r_sto.grid, color="#b9b8b3", linestyle="--", label="no order (y = I)")
    ax.set_xlim(0, min(r_sto.grid[-1], 3 * float(sto_rows["S"].max() or 1)))
    ax.set_ylim(0, min(r_sto.grid[-1], 3 * float(sto_rows["S"].max() or 1)))
    ax.set_xlabel("Stock at the start of the day, I")
    ax.set_ylabel("Order-up-to level y*(I)")
    ax.set_title("Optimal decision: order up to S when stock is below s, otherwise nothing")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "policy_curves.png", bbox_inches="tight")
    plt.close(fig)

    print(comparison.to_string(index=False), flush=True)
    print(sto_rows[["day", "s", "S", "violations", "capacity_capped"]].to_string(index=False), flush=True)
    frame = pd.DataFrame([{"group": c.group, "check": c.name, "passed": c.passed, "detail": c.detail} for c in checks])
    frame.to_csv(OUT / "checks_all.csv", index=False, lineterminator="\n")
    failed = frame[~frame["passed"]]
    print(f"Checks: {len(frame) - len(failed)} of {len(frame)} passed", flush=True)
    for r in failed.itertuples():
        print(f"  FAIL {r.group}: {r.check} ({r.detail})")
    sys.exit(1 if len(failed) else 0)


if __name__ == "__main__":
    main()
