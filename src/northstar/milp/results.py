"""Results module: copy a solved Layer 4 model into plain tables, and measure them."""
from dataclasses import dataclass, replace

import pandas as pd
import pyomo.environ as pyo

from northstar import closing_value
from northstar.lp import results as lp_results

from .model import CHANGEOVER, SETUP


@dataclass
class MILPSolution:
    mode: str  # lp, setup or changeover
    base: lp_results.Solution  # the LP's tables; its objective is the LP part of the cost
    objective: float  # total, including the setup block
    block_cost: float  # setup or changeover cost
    setups: dict  # 4a: (plant, family, day) -> raw value
    state: dict  # 4b: (plant, family, day) -> raw value
    moves: dict  # 4b: (plant, from, to, day) -> raw value


def extract(model, inst, report, mode):
    block = float(pyo.value(model.cost_setup))
    block = 0.0 if abs(block) < 1e-6 else block  # solver round-off such as -6e-12
    costs_only = lp_results.extract(model, inst, report)
    base = replace(costs_only, objective=report.objective - block, costs={**costs_only.costs, "setup or changeover": block})
    raw = lambda var: {key: float(pyo.value(var[key])) for key in var}
    return MILPSolution(
        mode, base, report.objective, block,
        raw(model.setup) if mode == SETUP else {},
        raw(model.line_state) if mode == CHANGEOVER else {},
        raw(model.changeover) if mode == CHANGEOVER else {},
    )


def from_lp(lp_solution):
    """Wrap an LP solution so all three models report through the same code."""
    base = replace(lp_solution, costs={**lp_solution.costs, "setup or changeover": 0.0})
    return MILPSolution("lp", base, lp_solution.objective, 0.0, {}, {}, {})


def _on(value):
    return value > 0.5


def line_schedule(inst, setup, sol, tolerance=1e-6):
    """One row per plant and day: what the line did, in hours and cases."""
    rows = []
    made = sol.base.production.set_index(["node_id", "product_id", "day"])["cases"]
    overtime = {(r.node_id, r.day): r.hours for r in sol.base.overtime.itertuples()}
    moves_list = sorted({(f, g) for _, f, g, _ in sol.moves})
    for p in inst.plants:
        for t in inst.periods:
            row = {"node_id": p, "day": t}
            hours = 0.0
            for f in inst.families:
                cases = max(float(made[p, f, t]), 0.0)
                row[f"{f}_cases"] = cases if cases > tolerance else 0.0
                row[f"{f}_hours"] = row[f"{f}_cases"] * inst.hours_per_case[p, f]
                hours += row[f"{f}_hours"]
            lost = paid = 0.0
            text = []
            if sol.mode == CHANGEOVER:
                row["start_setup"] = next(f for f in inst.families if _on(sol.state[p, f, t]))
                row["end_setup"] = next(f for f in inst.families if _on(sol.state[p, f, t + 1]))
                for f, g in moves_list:
                    if _on(sol.moves[p, f, g, t]):
                        lost += setup.changeover_hours[p, f, g]
                        paid += setup.changeover_cost[p, f, g]
                        text.append(f"{f}>{g}")
            elif sol.mode == SETUP:
                for f in inst.families:
                    if _on(sol.setups[p, f, t]):
                        lost += setup.setup_hours[p, f]
                        paid += setup.setup_cost[p, f]
                        text.append(f)
            row["setups_or_changeovers"] = " ".join(text)
            row["lost_hours"] = lost
            row["block_cost"] = paid
            row["production_hours"] = hours
            row["overtime_hours"] = max(overtime.get((p, t), 0.0), 0.0)
            row["regular_hours_available"] = inst.line_hours[p]
            rows.append(row)
    return pd.DataFrame(rows)


def metrics(inst, setup, sol):
    """The measures the comparison tables report, computed from the tables alone."""
    schedule = line_schedule(inst, setup, sol)
    F = inst.families
    family_days = int(sum((schedule[f"{f}_cases"] > 1e-6).sum() for f in F))
    both_days = int(((schedule[f"{F[0]}_cases"] > 1e-6) & (schedule[f"{F[1]}_cases"] > 1e-6)).sum())
    used = schedule["production_hours"] + schedule["lost_hours"]
    regular = schedule["regular_hours_available"]
    stock = sol.base.inventory
    tier = {**{n: "plant" for n in inst.plants}, **{n: "dc" for n in inst.dcs}, **{n: "market" for n in inst.markets}}
    by_day = stock.groupby("day")["cases"].sum()
    out = {
        "objective": sol.objective,
        "cost_production": sol.base.costs["production"],
        "cost_setup_or_changeover": sol.block_cost,
        "cost_transport": sol.base.costs["transport"],
        "cost_holding": sol.base.costs["holding"],
        "cost_overtime": sol.base.costs["overtime"],
        "cost_shortage": sol.base.costs["shortage"],
        "paid_setups": sum(_on(v) for v in sol.setups.values()),
        "changeovers": sum(_on(v) for v in sol.moves.values()),
        "round_trip_days": int((schedule["setups_or_changeovers"].str.count(">") >= 2).sum()),
        "production_family_days": family_days,
        "days_making_both_families": both_days,
        "changeover_hours": float(schedule["lost_hours"].sum()),
        "overtime_hours": float(schedule["overtime_hours"].sum()),
        "line_utilization": float(used.sum() / regular.sum()),
        "days_at_or_over_regular_hours": int((used >= regular - 1e-6).sum()),
        "average_stock_cases": float(by_day.mean()),
        "peak_stock_cases": float(by_day.max()),
        "lost_sales_cases": float(sol.base.shortages["shortage"].sum()),
    }
    # Reporting only (M14): never part of an objective.
    out.update(closing_value.evaluate(inst, sol.base.inventory))
    out["net_cost"] = out["objective"] - out["closing_stock_value"]
    for f in F:
        out[f"production_{f}"] = float(sol.base.production.query("product_id == @f")["cases"].sum())
    for p in inst.plants:
        part = schedule[schedule["node_id"] == p]
        out[f"utilization_{p}"] = float((part["production_hours"] + part["lost_hours"]).sum() / part["regular_hours_available"].sum())
        for f in F:
            out[f"production_{p}_{f}"] = float(part[f"{f}_cases"].sum())
    for name in ("plant", "dc", "market"):
        nodes = [n for n, kind in tier.items() if kind == name]
        out[f"average_stock_{name}"] = float(stock[stock["node_id"].isin(nodes)].groupby("day")["cases"].sum().mean())
    return out


def write_tables(inst, setup, sol, folder):
    """The LP's tables, plus the line schedule, in the same format as results/lp."""
    lp_results.write_tables(sol.base, folder)
    line_schedule(inst, setup, sol).round(4).to_csv(folder / "line_schedule.csv", index=False, lineterminator="\n")
