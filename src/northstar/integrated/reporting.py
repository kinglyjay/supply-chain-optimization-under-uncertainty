"""Charts and summary for Layer 5."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from northstar.data.report import COLORS, INK, STYLES
from northstar.milp.reporting import _style, md_table


def _save(fig, path):
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


PARTS = [("cost_production", "Production"), ("cost_transport", "Handling and per-case transport"), ("cost_trips", "Truck trips"), ("cost_premium", "Premium trucks"),
         ("cost_labor", "Regular labor"), ("cost_overtime", "Overtime"), ("cost_holding", "Holding"), ("cost_setup_or_changeover", "Changeovers"), ("cost_shortage", "Lost sales")]
PALETTE = COLORS + ["#008300", "#6250d6", "#e34948", "#52514e"]


def cost_figure(table, path, title):
    _style()
    frame = table.iloc[::-1]
    y = np.arange(len(frame))
    left = np.zeros(len(frame))
    fig, ax = plt.subplots(figsize=(10.5, 0.62 * len(frame) + 1.6))
    for (col, label), color in zip(PARTS, PALETTE):
        values = frame[col].fillna(0).to_numpy()
        ax.barh(y, values, left=left, height=0.58, color=color, label=label, edgecolor="#fcfcfb", linewidth=0.8)
        left += values
    for yy, total in zip(y, left):
        ax.text(total + 8000, yy, f"{total:,.0f}", va="center", fontsize=8.5, color=INK)
    ax.set_yticks(y, frame["Plan"])
    ax.set_xlim(0, left.max() * 1.15)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.grid(axis="y", visible=False)
    ax.legend(ncol=3, fontsize=7.5, loc="lower center", bbox_to_anchor=(0.45, -0.32 - 0.02 * len(frame)))
    ax.set_title(title)
    _save(fig, path)


def inventory_figure(plans, inst, path):
    _style()
    tiers = {"Plants": inst.plants, "DCs": inst.dcs, "Markets": inst.markets}
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.2), sharex=True)
    for ax, (tier, nodes) in zip(axes, tiers.items()):
        for i, (label, inventory) in enumerate(plans.items()):
            part = inventory[inventory["node_id"].isin(nodes)].groupby("day")["cases"].sum()
            ax.plot(part.index, part.values, color=COLORS[i], linestyle=STYLES[i], linewidth=1.7, label=label)
        ax.set_title(tier)
        ax.set_xlabel("Day")
        ax.set_xticks(sorted({1, *range(5, inst.horizon, 5), inst.horizon}))
        ax.set_ylim(bottom=0)
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    axes[0].set_ylabel("End-of-day stock (cases)")
    axes[0].legend(fontsize=7.5)
    fig.suptitle("Inventory by tier, base case", x=0.01, ha="left", fontweight="bold", fontsize=12)
    _save(fig, path)


def truck_figure(truck_table, inst, path):
    """How full each lane's trucks ran each day in the integrated plan."""
    _style()
    lanes = sorted(inst.lanes)
    grid = np.full((len(lanes), len(inst.periods)), np.nan)
    trips = np.zeros_like(grid)
    for r in truck_table.itertuples():
        i, j = lanes.index(r.lane_id), r.ship_day - 1
        grid[i, j] = r.fill
        trips[i, j] = r.trips
    ramp = matplotlib.colors.LinearSegmentedColormap.from_list("blue", ["#f4f8fd", "#86b6ef", "#2a78d6", "#0d366b"])
    fig, ax = plt.subplots(figsize=(10.5, 4.2))
    image = ax.imshow(grid, aspect="auto", cmap=ramp, vmin=0, vmax=1)
    for i in range(len(lanes)):
        for j in range(len(inst.periods)):
            if trips[i, j]:
                ax.text(j, i, f"{int(trips[i, j])}", ha="center", va="center", fontsize=6.5, color="#fcfcfb" if grid[i, j] > 0.6 else INK)
    ax.set_xticks(range(len(inst.periods)), inst.periods)
    ax.set_yticks(range(len(lanes)), lanes)
    ax.set_xlabel("Dispatch day")
    ax.grid(False)
    fig.colorbar(image, ax=ax, label="Share of truck space used")
    ax.set_title("Integrated plan: trips per lane and day (number) and how full they ran (colour)")
    _save(fig, path)


def workforce_figure(workforce, res, inst, path):
    _style()
    fig, axes = plt.subplots(len(inst.plants), 1, figsize=(10.5, 2.6 * len(inst.plants)), sharex=True)
    for ax, p in zip(np.atleast_1d(axes), inst.plants):
        part = workforce[workforce["node_id"] == p].sort_values("day")
        bottom = np.zeros(len(part))
        for i, k in enumerate(res.shifts):
            values = part[f"shift_{k}_workers"].to_numpy()
            ax.bar(part["day"], values, bottom=bottom, width=0.72, color=COLORS[i], label=f"Shift {k}", edgecolor="#fcfcfb", linewidth=0.8)
            bottom += values
        ax.axhline(res.crew[p], color=INK, linewidth=1, label=f"One full crew ({res.crew[p]:.0f})")
        ax.set_ylabel("Workers")
        ax.set_title(p, fontsize=10)
        ax.grid(axis="x", visible=False)
    axes[0].legend(ncol=4, fontsize=8, loc="upper right")
    axes[-1].set_xlabel("Day")
    axes[-1].set_xticks(inst.periods)
    fig.suptitle("Integrated plan: workers scheduled per shift", x=0.01, ha="left", fontweight="bold", fontsize=12)
    _save(fig, path)


def write_summary(out, comparison, solver_table):
    money = ",.0f"
    cols = ["Plan", "Accounting", "objective", "cost_production", "cost_transport", "cost_trips", "cost_premium", "cost_labor", "cost_overtime", "cost_holding", "cost_setup_or_changeover", "cost_shortage",
            "changeovers", "lost_sales_cases", "average_stock_cases", "truck_trips", "truck_fill", "premium_truck_days", "shift_days_open", "worker_shifts", "overtime_hours"]
    view = comparison[[c for c in cols if c in comparison.columns]]
    fmt = {c: money for c in view.columns if c.startswith("cost_") or c in ("objective", "average_stock_cases")}
    fmt.update({"truck_fill": ".1%", "overtime_hours": ".1f", "lost_sales_cases": ",.1f"})
    lines = [
        "# Layer 5 results: integrated workforce and transportation MILP", "",
        "Generated by `run_integrated.py --solve`. The reading of these results is in `docs/integrated_formulation.md`.", "",
        "## Plans compared, base case", "", md_table(view, fmt), "",
        "## Solver performance", "", md_table(solver_table, {"Objective": ",.2f", "Proven bound": ",.2f", "Gap": ".2%", "Seconds": ",.1f"}), "",
        "## Figures", "",
    ]
    lines += [f"![{n}](figures/{n}.png)" for n in ("cost_by_part", "inventory_by_tier", "truck_loads", "workforce", "schedule")]
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
