"""Task 8 analysis: score candidate plans on expected cost and CVaR, pick one per lambda, and describe them.

Every candidate has been scored on all 30 scenarios (its stage 1 fixed, each scenario's recourse solved on
its own). With stage 1 fixed, solving each scenario for its own lowest cost is also best for expected
cost + lambda x CVaR, because CVaR can only rise when any scenario's cost rises. So one scoring gives a
plan's expected cost, CVaR and worst case for every lambda at once.
"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import pyomo.environ as pyo

from northstar.data.report import COLORS, INK, STYLES
from northstar.milp.reporting import _style

from . import risk
from . import solve as ss

fmt = matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}")


def profile(problem, scenarios, alpha, report_alpha):
    """A plan's cost distribution over the scenarios."""
    ids = [s.id for s in scenarios]
    costs = [ss.scenario_cost(problem.runs[i]) for i in ids]
    probs = [s.probability for s in scenarios]
    worst = max(range(len(ids)), key=lambda k: costs[k])
    return {"expected": sum(c * p for c, p in zip(costs, probs)), "cvar": risk.cvar(costs, probs, alpha), "cvar_report": risk.cvar(costs, probs, report_alpha),
            "var": risk.var(costs, probs, alpha), "worst": costs[worst], "worst_scenario": ids[worst], "costs": dict(zip(ids, costs))}


def pareto(rows):
    """Mark candidates that another candidate beats on both expected cost and CVaR (dominated)."""
    for r in rows:
        r["dominated"] = any(o is not r and o["expected"] <= r["expected"] + 1e-6 and o["cvar"] <= r["cvar"] + 1e-6
                             and (o["expected"] < r["expected"] - 1e-6 or o["cvar"] < r["cvar"] - 1e-6) for o in rows)
    return rows


def choose(rows, lam):
    return min(rows, key=lambda r: r["expected"] + lam * r["cvar"])


def lower_bound(lam, alpha, sp_lower, ws_lowers, probs):
    """A proven floor on min (expected + lam x CVaR) over every plan, not just the candidates.

    For any plan, expected cost >= the SP optimum >= SP's proven bound, and each scenario's cost >= that
    scenario's perfect-information bound, so its CVaR >= the CVaR of those bounds (CVaR rises with each cost).
    """
    c = risk.cvar(ws_lowers, probs, alpha)
    return max(sp_lower, sum(l * p for l, p in zip(ws_lowers, probs))) + lam * c


def decisions(problem, inst, res, scenarios):
    """Stage-1 commitments and expected operations of a plan."""
    s1 = problem.stage1
    out = {}
    for p in inst.plants:
        out[f"{p} shift-days"] = sum(v for (q, k, t), v in s1["shift_open"].items() if q == p)
        out[f"{p} worker-shifts"] = sum(v for (q, k, t), v in s1["workers"].items() if q == p)
    out["Booked trips"] = sum(s1["booked"].values())
    probs = {s.id: s.probability for s in scenarios}
    exp = lambda f: sum(probs[s.id] * f(problem.runs[s.id].model) for s in scenarios)
    for p in inst.plants:
        for fam in inst.families:
            out[f"Production {p} {fam}"] = exp(lambda m: sum(pyo.value(m.make[p, fam, t]) for t in inst.periods))
    plant_dc = [a for a, l in inst.lanes.items() if l.origin in inst.plants]
    dc_mkt = [a for a, l in inst.lanes.items() if l.dest in inst.markets]
    out["Shipped plant to DC"] = exp(lambda m: sum(pyo.value(m.ship[k]) for k in m.ship if k[0] in plant_dc))
    out["Shipped DC to market"] = exp(lambda m: sum(pyo.value(m.ship[k]) for k in m.ship if k[0] in dc_mkt))
    out["Extra trips"] = exp(lambda m: sum(pyo.value(v) for v in m.extra_trips.values()))
    out["Premium truck-days"] = exp(lambda m: sum(pyo.value(v) for v in m.extra_trucks.values()))
    out["Overtime hours"] = exp(lambda m: sum(pyo.value(v) for v in m.overtime.values()) if hasattr(m, "overtime") else 0.0)
    return out


def service(problem, scenarios):
    """Fill rates and lost sales: expected and in the worst scenario for each."""
    rows = []
    for s in scenarios:
        m = problem.runs[s.id].model
        demand = sum(s.demand.values())
        lost = sum(pyo.value(m.short[k]) for k in m.short)
        late = sum(pyo.value(m.deliver[k]) for k in m.deliver if k[3] > 0) if hasattr(m, "deliver") else 0.0
        rows.append((s.probability, lost, 1 - lost / demand, 1 - (lost + late) / demand))
    return {"Expected lost cases": sum(p * l for p, l, _, _ in rows), "Worst-scenario lost cases": max(l for _, l, _, _ in rows),
            "Expected eventual fill": sum(p * f for p, _, f, _ in rows), "Worst-scenario eventual fill": min(f for _, _, f, _ in rows),
            "Expected on-time fill": sum(p * f for p, _, _, f in rows)}


def frontier_chart(rows, chosen, path):
    _style()
    fig, ax = plt.subplots(figsize=(9, 5))
    dom = [r for r in rows if r["dominated"]]
    front = sorted((r for r in rows if not r["dominated"]), key=lambda r: r["expected"])
    ax.scatter([r["expected"] for r in dom], [r["cvar"] for r in dom], color="#b9b8b3", s=28, label="Dominated candidate", zorder=2)
    ax.plot([r["expected"] for r in front], [r["cvar"] for r in front], color=COLORS[0], marker="o", linewidth=1.8, label="Non-dominated (frontier)", zorder=3)
    by_plan = {}
    for lam, r in chosen.items():  # one label per chosen plan, listing every lambda that chose it
        by_plan.setdefault(r["name"], (r, []))[1].append(lam)
    for r, lams in by_plan.values():
        ax.annotate("λ = " + ", ".join(f"{l:g}" for l in lams), (r["expected"], r["cvar"]), textcoords="offset points", xytext=(6, 6), fontsize=8.5, color=INK)
    ax.xaxis.set_major_formatter(fmt)
    ax.yaxis.set_major_formatter(fmt)
    ax.set_xlabel("Expected cost (CU)")
    ax.set_ylabel("CVaR 95% (CU): mean cost of the worst 5%")
    ax.set_title("Expected cost against tail risk")
    ax.legend(frameon=False)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def distribution_chart(chosen, outage_ids, path):
    _style()
    fig, ax = plt.subplots(figsize=(10, 4.2))
    for i, (lam, r) in enumerate(chosen.items()):
        pts = sorted(r["costs"].items(), key=lambda kv: kv[1])
        ax.plot(range(1, len(pts) + 1), [c for _, c in pts], color=COLORS[i % len(COLORS)], linestyle=STYLES[i % len(STYLES)], marker="o", markersize=3, label=f"λ={lam:g}")
        for x, (sid, c) in enumerate(pts, start=1):
            if sid in outage_ids:
                ax.scatter([x], [c], facecolors="none", edgecolors=INK, s=46, linewidths=0.9, zorder=4)
    ax.set_xlabel("Scenarios, cheapest to dearest (circled: plant outage)")
    ax.set_ylabel("Scenario cost (CU)")
    ax.yaxis.set_major_formatter(fmt)
    ax.set_title("Scenario costs under each lambda's plan")
    ax.legend(frameon=False, ncol=5)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def table(rows):
    return pd.DataFrame(rows)
