"""Write the LP's summary, validation report and charts."""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

from northstar.data.report import COLORS, STYLES, _md_table, _style

from . import results


def _save(fig, path):
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def _panels(sol, frame, nodes, families, ylabel, title, path, value="cases"):
    fig, axes = plt.subplots(len(nodes), 1, figsize=(10, 2.6 * len(nodes)), sharex=True)
    axes = np.atleast_1d(axes)
    for ax, node in zip(axes, nodes):
        for i, family in enumerate(families):
            part = frame[(frame["node_id"] == node) & (frame["product_id"] == family)].sort_values("day")
            ax.plot(part["day"], part[value], color=COLORS[i], linestyle=STYLES[i], marker="o", markersize=3.5, linewidth=1.5, label=family)
        ax.set_title(node)
        ax.set_ylabel(ylabel)
        ax.set_ylim(0, max(1.0, frame[frame["node_id"] == node][value].max() * 1.1))
    axes[0].legend(ncol=2, loc="upper right")
    axes[-1].set_xlabel("Day")
    axes[-1].set_xticks(range(1, 22))
    fig.suptitle(title, x=0.01, ha="left", fontweight="bold", fontsize=12)
    _save(fig, path)


def _shipment_heatmap(sol, path):
    wide = sol.shipments.groupby(["lane_id", "ship_day"])["cases"].sum().unstack(fill_value=0.0).reindex(columns=range(1, 22), fill_value=0.0)
    ramp = LinearSegmentedColormap.from_list("blue", ["#f4f8fd", "#86b6ef", "#2a78d6", "#0d366b"])
    fig, ax = plt.subplots(figsize=(10, 5))
    image = ax.imshow(results.clean(wide.stack().rename("cases").reset_index()).pivot(index="lane_id", columns="ship_day", values="cases").values, aspect="auto", cmap=ramp, vmin=0)
    ax.set_xticks(range(21), range(1, 22))
    ax.set_yticks(range(len(wide)), wide.index)
    ax.set_xlabel("Dispatch day")
    ax.grid(False)
    fig.colorbar(image, ax=ax, label="Cases dispatched, both families")
    ax.set_title("Daily shipments by lane")
    _save(fig, path)


def _charts(run, folder):
    folder.mkdir(parents=True, exist_ok=True)
    inst, sol = run["inst"], run["solution"]
    _style()
    _panels(sol, sol.production, inst.plants, inst.families, "Cases", "Daily production, base case", folder / "production.png")
    _panels(sol, sol.inventory, [*inst.plants, *inst.dcs], inst.families, "Cases", "End-of-day inventory at plants and DCs, base case", folder / "inventory.png")
    _panels(sol, sol.inventory, inst.markets, inst.families, "Cases", "End-of-day inventory at markets, base case", folder / "inventory_markets.png")
    _shipment_heatmap(sol, folder / "shipments.png")


def _wide(frame, index, value, columns="day"):
    table = results.clean(frame, value).pivot_table(index=index, columns=columns, values=value, aggfunc="sum", fill_value=0.0)
    return table.round(0).astype(int).reset_index()


def _comparison(runs):
    rows = []
    for name, run in runs.items():
        sol = run["solution"]
        if sol is None:
            rows.append((name, run["label"], run["report"].status, "-", "-", "-", "-", "-", "-", "-", "-"))
            continue
        _, by_market = results.fill_rates(sol)
        c = sol.costs
        lost = sol.shortages["shortage"].sum()
        rows.append((name, run["label"], "optimal", f"{sol.objective:,.0f}", f"{c['production']:,.0f}", f"{c['holding']:,.0f}", f"{c['transport']:,.0f}",
                     f"{c['shortage']:,.0f}", f"{c['overtime']:,.0f}", f"{lost:,.0f}", f"{by_market['fill_rate'].min() * 100:.2f}%"))
    return pd.DataFrame(rows, columns=["Case", "Description", "Status", "Total cost", "Production", "Holding", "Transport", "Shortage", "Overtime", "Lost cases", "Lowest market fill"])


def _utilization(inst, sol):
    hours = sol.production.groupby(["node_id", "day"])["line_hours"].sum().reset_index()
    rows = []
    for plant, part in hours.groupby("node_id"):
        limit = inst.line_hours[plant]
        rows.append((plant, limit, part["line_hours"].mean(), part["line_hours"].mean() / limit * 100, int((part["line_hours"] >= limit - 1e-6).sum())))
    return pd.DataFrame(rows, columns=["Plant", "Line hours/day", "Mean hours used", "Utilization %", "Days at full capacity"])


def _stock_summary(inst, sol):
    rows = []
    for node in inst.stock_nodes:
        part = sol.inventory[sol.inventory["node_id"] == node].groupby("day")["cases"].sum()
        opening = sum(inst.initial_inventory[node, f] for f in inst.families)
        target = sum(inst.ending_stock.get((node, f), 0.0) for f in inst.families) if inst.options.ending_stock else 0.0
        rows.append((node, opening, part.max(), part.iloc[-1], target, inst.storage[node]))
    return pd.DataFrame(rows, columns=["Node", "Opening", "Highest end of day", "End of day 21", "Ending target", "Storage limit"])


def _lane_summary(inst, sol):
    totals = sol.shipments.groupby("lane_id")["cases"].sum()
    rows = [(a, inst.lanes[a].lead_time, inst.lanes[a].unit_cost, results.clean(totals.rename("cases").reset_index()).set_index("lane_id")["cases"][a]) for a in inst.lanes]
    return pd.DataFrame(rows, columns=["Lane", "Lead days", "Cost per case", "Total cases"])


def write_summary(runs, empty_status, path):
    base = runs["base"]
    inst, sol = base["inst"], base["solution"]
    pair, market = results.fill_rates(sol)
    pair = pair.rename(columns={"node_id": "Market", "product_id": "Family", "demand": "Demand", "shortage": "Lost", "fill_rate": "Fill rate"})
    market = market.rename(columns={"node_id": "Market", "demand": "Demand", "shortage": "Lost", "fill_rate": "Fill rate"})
    costs = pd.DataFrame([(k.capitalize(), v, v / sol.objective * 100) for k, v in sol.costs.items()], columns=["Cost", "CU", "Share %"])
    lost_by_day = sol.shortages.groupby("day")["shortage"].sum()
    sections = [
        "# Layer 1 LP results", "",
        "Generated by `run_lp.py`. Costs are in synthetic cost units (CU), so compare them relatively. The LP uses the point forecast and no outages. It has no setups, changeovers, workers or whole truck trips, so cost is understated relative to later layers.", "",
        f"**Base case optimal objective: {sol.objective:,.2f} CU.** HiGHS status: {sol.status}. Capacity case C = 1.75, which gives {inst.line_hours['P1']:.2f} line hours a day at P1 and {inst.line_hours['P2']:.2f} at P2.", "",
        f"**With no market stock and an empty pipeline, the model is {empty_status}:** nothing can reach a market on day 1, and San Francisco's day 1 demand is more than 5% of its total. The base case therefore opens with market stock.", "",
        "## Cost breakdown", "", _md_table(costs), "",
        "## All cases", "", _md_table(_comparison(runs)), "",
        "## Plant utilization", "", _md_table(_utilization(inst, sol)), "",
        "## Daily production (cases)", "", _md_table(_wide(sol.production, ["node_id", "product_id"], "cases")), "",
        "## Daily shipments by dispatch day (cases, both families)", "", _md_table(_wide(sol.shipments, ["lane_id"], "cases", "ship_day")), "",
        "Shipments on the last day of each lane are absent because they would arrive after day 21.", "",
        "## Total shipments by lane", "", _md_table(_lane_summary(inst, sol)), "",
        "## End-of-day inventory (cases)", "", _md_table(_wide(sol.inventory, ["node_id", "product_id"], "cases")), "",
        "## Inventory summary (cases, both families)", "", _md_table(_stock_summary(inst, sol)), "",
        "## Market fill rate", "", _md_table(market, "{:,.4f}"), "",
        "## Fill rate by market and family", "", _md_table(pair, "{:,.4f}"), "",
        "## Lost cases by day, all markets", "", _md_table(results.clean(lost_by_day.rename("Lost cases").reset_index(), "Lost cases").round(1)), "",
    ]
    Path(path).write_text("\n".join(sections), encoding="utf-8", newline="\n")


def write_validation(runs, examples_table, empty_status, path):
    lines = ["# Layer 1 validation report", "", "Generated by `run_lp.py`. The checks use only instance data and the solution tables, never the Pyomo model.", "",
             "## Hand-calculated examples", "", _md_table(examples_table), "",
             f"Full instance with no market stock and an empty pipeline: **{empty_status}**, as the data predicts.", "",
             "## Checks by case", "", "| Case | Passed | Total | Status |", "|---|---:|---:|---|"]
    for name, run in runs.items():
        if not run["checks"]:
            lines.append(f"| {name} | - | - | {run['report'].status} |")
            continue
        passed, total, _ = validation_summary(run["checks"])
        lines.append(f"| {name} | {passed} | {total} | {run['report'].status} |")
    lines += ["", "## Base case checks", "", "| Group | Check | Result | Detail |", "|---|---|---|---|"]
    lines += [f"| {c.group} | {c.name} | {'PASS' if c.passed else 'FAIL'} | {c.detail} |" for c in runs["base"]["checks"]]
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def validation_summary(checks):
    failed = [c for c in checks if not c.passed]
    return len(checks) - len(failed), len(checks), failed


def write_case_comparison(runs, path):
    rows = []
    for name, run in runs.items():
        sol = run["solution"]
        if sol is None:
            continue
        base = runs["base"]["solution"].objective
        rows.append({"Case": name, "Description": run["label"], "Total cost": round(sol.objective, 2), "Change from base %": round((sol.objective / base - 1) * 100, 2),
                     "Production": round(sol.costs["production"], 2), "Holding": round(sol.costs["holding"], 2), "Transport": round(sol.costs["transport"], 2),
                     "Shortage": round(sol.costs["shortage"], 2), "Overtime": round(sol.costs["overtime"], 2)})
    pd.DataFrame(rows).to_csv(path, index=False, lineterminator="\n")


def write_all(runs, examples_table, empty_status, folder):
    folder = Path(folder)
    write_case_comparison(runs, folder / "case_comparison.csv")
    write_summary(runs, empty_status, folder / "summary.md")
    write_validation(runs, examples_table, empty_status, folder / "validation_report.md")
    _charts(runs["base"], folder / "figures")
