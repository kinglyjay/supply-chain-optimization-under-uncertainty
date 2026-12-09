"""Charts and the summary for the siloed baseline."""
from pathlib import Path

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


def cost_figure(comparison, path):
    """Total cost by case: LP, 4b and the baseline on the same per-case basis."""
    _style()
    cases = comparison["Case"].tolist()
    series = [("Continuous LP", comparison["LP"]), ("4b MILP", comparison["4b MILP"]), ("Siloed baseline", comparison["Per-case cost"])]
    x = np.arange(len(cases))
    width = 0.26
    fig, ax = plt.subplots(figsize=(10, 3.8))
    for i, (label, values) in enumerate(series):
        bars = ax.bar(x + (i - 1) * width, values, width=width * 0.92, color=COLORS[i], label=label)
        for bar, v in zip(bars, values):
            ax.text(bar.get_x() + bar.get_width() / 2, v, f"{v / 1000:,.0f}k", ha="center", va="bottom", fontsize=7, color=INK)
    ax.set_xticks(x, cases)
    ax.set_ylabel("Total cost (CU), per-case basis")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.grid(axis="x", visible=False)
    ax.legend(fontsize=8, loc="upper right")
    ax.set_title("Siloed baseline against the optimized plans (provisional)")
    _save(fig, path)


def parts_figure(comparison, milp_dir, path):
    """Where the base-case money goes, per-case basis, LP vs 4b vs baseline."""
    _style()
    milp = pd.read_csv(milp_dir / "comparison_all_cases.csv")
    base = milp[milp["Case"] == "Base, C = 1.75"].set_index("Model")
    b = comparison[comparison["Case"] == "Base, C = 1.75"].iloc[0]
    parts = [("cost_production", "Production"), ("cost_transport", "Transport"), ("cost_holding", "Holding"), ("cost_setup_or_changeover", "Changeovers"), ("cost_overtime", "Overtime"), ("cost_shortage", "Lost sales")]
    rows = {"Continuous LP": base.loc["Continuous LP"], "4b MILP": base.loc["4b MILP: changeovers"], "Siloed baseline": b}
    fig, ax = plt.subplots(figsize=(10, 3.0))
    labels = list(rows)[::-1]
    left = np.zeros(len(labels))
    for (column, name), color in zip(parts, COLORS):
        values = np.array([float(rows[k][column]) for k in labels])
        ax.barh(labels, values, left=left, height=0.55, color=color, label=name, edgecolor="#fcfcfb", linewidth=0.8)
        left += values
    for y, total in enumerate(left):
        ax.text(total + 10000, y, f"{total:,.0f} CU", va="center", fontsize=9, color=INK)
    ax.set_xlim(0, left.max() * 1.18)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.grid(axis="y", visible=False)
    ax.legend(ncol=6, fontsize=8, loc="lower center", bbox_to_anchor=(0.45, -0.5))
    ax.set_title("Cost by part, base case, per-case basis")
    _save(fig, path)


def inventory_figure(kept, milp_dir, path):
    """Network stock per day by tier: the baseline against the LP and 4b."""
    _style()
    inst = kept["base"]["inst"]
    frames = {"Continuous LP": pd.read_csv(milp_dir / "base" / "lp" / "inventory_trajectories.csv"),
              "4b MILP": pd.read_csv(milp_dir / "base" / "changeovers" / "inventory_trajectories.csv"),
              "Siloed baseline": kept["base"]["sim"].inventory}
    tiers = {"Plants": inst.plants, "DCs": inst.dcs, "Markets": inst.markets}
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.2), sharex=True)
    for ax, (tier, nodes) in zip(axes, tiers.items()):
        for i, (label, frame) in enumerate(frames.items()):
            part = frame[frame["node_id"].isin(nodes)].groupby("day")["cases"].sum()
            ax.plot(part.index, part.values, color=COLORS[i], linestyle=STYLES[i], linewidth=1.7, label=label)
        ax.set_title(tier)
        ax.set_xlabel("Day")
        ax.set_xticks(sorted({1, *range(5, inst.horizon, 5), inst.horizon}))
        ax.set_ylim(bottom=0)
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    axes[0].set_ylabel("End-of-day stock (cases)")
    axes[0].legend(fontsize=8)
    fig.suptitle("Inventory by tier, base case", x=0.01, ha="left", fontweight="bold", fontsize=12)
    _save(fig, path)


def truck_figure(sim, path):
    """Share of each lane's daily truck space used: fixed trucks run whether full or not."""
    _style()
    loads = sim.loads.copy()
    loads["used"] = loads["cases"] / loads["capacity"]
    wide = loads.pivot_table(index="lane_id", columns="day", values="used")
    ramp = matplotlib.colors.LinearSegmentedColormap.from_list("blue", ["#f4f8fd", "#86b6ef", "#2a78d6", "#0d366b"])
    fig, ax = plt.subplots(figsize=(10, 3.4))
    image = ax.imshow(wide.values, aspect="auto", cmap=ramp, vmin=0, vmax=1)
    ax.set_xticks(range(wide.shape[1]), wide.columns)
    ax.set_yticks(range(len(wide)), wide.index)
    ax.set_xlabel("Dispatch day")
    ax.grid(False)
    fig.colorbar(image, ax=ax, label="Share of truck space used")
    ax.set_title("Fixed trucks: how full they ran, base case")
    _save(fig, path)


def write_figures(kept, comparison, root, folder, milp_dir=None):
    """milp_dir: where run_milp.py wrote the same data's LP and 4b plans (default results/milp)."""
    milp_dir = Path(root) / "results" / "milp" if milp_dir is None else Path(milp_dir)
    cost_figure(comparison, folder / "cost_comparison.png")
    parts_figure(comparison, milp_dir, folder / "cost_by_part.png")
    inventory_figure(kept, milp_dir, folder / "inventory_by_tier.png")
    truck_figure(kept["base"]["sim"], folder / "truck_loads.png")


def write_summary(out, comparison, parts, sensitivity, base_sim, closing):
    money = ",.0f"
    view = comparison[["Case", "Per-case cost", "Whole-truck cost", "LP", "4b MILP", "Baseline above 4b (per-case)", "changeovers", "overtime_hours", "average_stock_cases", "Lowest market fill", "Ending shortfall vs targets (cases)", "Ending stock above targets (cases)", "Truck space used", "Physical checks"]]
    trucks = pd.DataFrame([{"Lane": lane, "Trucks per day": n, "Trips paid": base_sim.trips[lane]} for lane, n in base_sim.network.trucks.items()])
    lines = [
        "# Siloed baseline results (provisional)", "",
        "Generated by `run_baseline.py`. The rules and their reading are in `docs/baseline.md`. **Don't claim savings from these numbers before Week 9 re-costs the baseline and the integrated model on one basis.**", "",
        "Per-case cost uses exactly the 4b objective, so it's comparable with 4b now. Whole-truck cost is the baseline's own bill, with every scheduled truck paid in full.", "",
        "## Comparison", "",
        md_table(view, {"Per-case cost": money, "Whole-truck cost": money, "LP": money, "4b MILP": money, "Baseline above 4b (per-case)": "+.1%", "overtime_hours": ".1f", "average_stock_cases": money, "Lowest market fill": ".2%", "Ending shortfall vs targets (cases)": ",.1f", "Ending stock above targets (cases)": money, "Truck space used": ".1%"}), "",
        "## Closing-stock value (reporting only, M14)", "",
        "Every plan's last-day stock valued by one rule: the cheapest cost to make each case and move it to where it sits. Net cost = operating cost - closing-stock value. Operating cost stays the headline.", "",
        md_table(closing, {"Operating cost": money, "Closing stock value": money, "Net cost": money, "Stock above last-day targets (cases)": money, "Ending service gap (cases)": ",.1f"}), "",
        "## Cost by part", "",
        md_table(parts, {c: money for c in parts.columns if c not in ("Case", "Basis")}), "",
        "## Order size (W3), base data", "",
        md_table(sensitivity, {"Per-case cost": money, "Whole-truck cost": money, "Holding": money, "Overtime": money, "Average stock": money, "Lost cases": ",.1f", "Lowest market fill": ".2%"}), "",
        "## Truck schedule, base data", "",
        md_table(trucks), "",
        "## Figures", "",
    ]
    lines += [f"![{n}](figures/{n}.png)" for n in ("cost_comparison", "cost_by_part", "inventory_by_tier", "truck_loads")]
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
