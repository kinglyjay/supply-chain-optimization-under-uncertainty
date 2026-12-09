"""Write Layer 4's charts. Tables and the summary are written by run_milp.py."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from northstar.data.report import COLORS, GRID, INK, MUTED, STYLES
from northstar.data.report import _style as _project_style


def _style():
    _project_style()
    plt.rcParams["axes.axisbelow"] = True  # gridlines sit behind the bars


def md_table(frame, formats=None):
    """A markdown table. formats: {column: format string}."""
    formats = formats or {}
    lines = ["| " + " | ".join(str(c) for c in frame.columns) + " |", "|" + "---|" * len(frame.columns)]
    for row in frame.to_dict("records"):
        cells = []
        for column, value in row.items():
            if value is None or value != value:
                cells.append("")
            elif column in formats:
                cells.append(format(value, formats[column]))
            else:
                cells.append(str(value))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _save(fig, path):
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def _stacked_bars(ax, ordered, values_by_label, colors):
    """Daily stacks with a thin surface gap, so segments read separately."""
    bottom = np.zeros(len(ordered))
    days = ordered["day"].to_numpy()
    for (label, values), color in zip(values_by_label.items(), colors):
        ax.bar(days, values, bottom=bottom, width=0.72, color=color, label=label, edgecolor="#fcfcfb", linewidth=0.8)
        bottom = bottom + values


def schedule_figure(runs, inst, path, title):
    """Line hours per day, one column per model and one row per plant. runs: {label: schedule frame}."""
    _style()
    F = inst.families
    fig, axes = plt.subplots(len(inst.plants), len(runs), figsize=(4.6 * len(runs), 3.0 * len(inst.plants)), sharex=True, sharey=True, squeeze=False)
    for col, (label, schedule) in enumerate(runs.items()):
        for row, plant in enumerate(inst.plants):
            ax = axes[row][col]
            part = schedule[schedule["node_id"] == plant].sort_values("day")
            values = {f"{f} production": part[f"{f}_hours"].to_numpy() for f in F}
            values["Changeover or setup time"] = part["lost_hours"].to_numpy()
            _stacked_bars(ax, part, values, COLORS[:3])
            H = inst.line_hours[plant]
            ax.axhline(H, color=INK, linewidth=1.1, label="Regular line hours")
            ax.axhline(H + inst.overtime_cap[plant], color=MUTED, linewidth=1.1, linestyle="--", label="With full overtime")
            used = part["production_hours"].to_numpy() + part["lost_hours"].to_numpy()
            for day, text, top in zip(part["day"], part["setups_or_changeovers"], used):
                if ">" in str(text):
                    ax.annotate(str(text).replace(">", "→").replace(" ", "\n"), (day, top), xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=6, color=MUTED)
            ax.set_title(f"{plant}: {label}", fontsize=10)
            ax.grid(axis="x", visible=False)
            if col == 0:
                ax.set_ylabel("Line hours")
            if row == len(inst.plants) - 1:
                ax.set_xlabel("Day")
                ax.set_xticks(sorted({1, *range(5, inst.horizon, 5), inst.horizon}))
    handles, labels = axes[0][0].get_legend_handles_labels()
    fig.legend(handles, labels, ncol=5, loc="lower center", bbox_to_anchor=(0.5, -0.04), fontsize=8)
    fig.suptitle(title, x=0.01, ha="left", fontweight="bold", fontsize=12)
    _save(fig, path)


def state_figure(runs, inst, path, title):
    """Line configuration through the horizon: which family each line starts each day on, and each switch."""
    _style()
    F = inst.families
    fig, axes = plt.subplots(len(runs), 1, figsize=(10, 1.5 * len(runs) + 0.9), sharex=True, squeeze=False)
    for ax, (label, schedule) in zip(axes[:, 0], runs.items()):
        for y, plant in enumerate(reversed(inst.plants)):
            part = schedule[schedule["node_id"] == plant].sort_values("day")
            for r in part.itertuples():
                ax.barh(y, 0.94, left=r.day - 0.47, height=0.62, color=COLORS[F.index(r.start_setup)], edgecolor="none")
                if str(r.setups_or_changeovers):
                    ax.plot([r.day], [y], marker="v", markersize=8, color=INK, markeredgecolor="#fcfcfb", markeredgewidth=1)
        ax.set_yticks(range(len(inst.plants)), list(reversed(inst.plants)))
        ax.set_ylim(-0.55, len(inst.plants) - 0.45)
        ax.set_title(label, fontsize=10)
        ax.grid(False)
    axes[-1, 0].set_xlabel("Day")
    axes[-1, 0].set_xticks(range(1, 22))
    handles = [plt.Rectangle((0, 0), 1, 1, color=COLORS[i]) for i in range(len(F))] + [plt.Line2D([], [], marker="v", linestyle="", color=INK, markersize=8)]
    fig.legend(handles, [f"Set up for {f} at start of day" for f in F] + ["Changeover during the day"], ncol=3, loc="lower center", bbox_to_anchor=(0.5, -0.05), fontsize=8)
    fig.suptitle(title, x=0.01, ha="left", fontweight="bold", fontsize=12)
    _save(fig, path)


def cost_figure(comparison, path):
    _style()
    parts = [("cost_production", "Production"), ("cost_transport", "Transport"), ("cost_holding", "Holding"), ("cost_setup_or_changeover", "Setups or changeovers"), ("cost_overtime", "Overtime")]
    frame = comparison.iloc[::-1]
    y = np.arange(len(frame))
    left = np.zeros(len(frame))
    fig, ax = plt.subplots(figsize=(10, 3.2))
    for (column, label), color in zip(parts, COLORS):
        values = frame[column].to_numpy()
        ax.barh(y, values, left=left, height=0.55, color=color, label=label, edgecolor="#fcfcfb", linewidth=0.8)
        left += values
    for yy, total in zip(y, left):
        ax.text(total + 6000, yy, f"{total:,.0f} CU", va="center", color=INK, fontsize=9)
    ax.set_yticks(y, frame["Model"])
    ax.set_xlim(0, left.max() * 1.15)
    ax.set_xlabel("Total cost (CU)")
    ax.grid(axis="y", visible=False)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.legend(ncol=5, loc="lower center", bbox_to_anchor=(0.45, -0.42), fontsize=8)
    ax.set_title("Cost by part: base case, C = 1.75")
    _save(fig, path)


def production_figure(comparison, inst, path):
    """Who makes what: the headline change once switching costs money."""
    _style()
    pairs = [(p, f) for p in inst.plants for f in inst.families]
    x = np.arange(len(pairs))
    width = 0.8 / len(comparison)
    fig, ax = plt.subplots(figsize=(10, 3.6))
    for i, row in enumerate(comparison.itertuples()):
        values = [getattr(row, f"production_{p}_{f}") for p, f in pairs]
        ax.bar(x + i * width - 0.4 + width / 2, values, width=width * 0.92, color=COLORS[i], label=row.Model)
    ax.set_xticks(x, [f"{p} {f}" for p, f in pairs])
    ax.set_ylabel(f"Cases over {inst.horizon} days")
    ax.grid(axis="x", visible=False)
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.legend(loc="upper right", fontsize=8)
    ax.set_title("Production by plant and family: base case, C = 1.75")
    _save(fig, path)


def inventory_figure(solutions, inst, path):
    """Total stock per day, by tier, with one line per model."""
    _style()
    tiers = {"Plants": inst.plants, "DCs": inst.dcs, "Markets": inst.markets}
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.2), sharex=True)
    for ax, (tier, nodes) in zip(axes, tiers.items()):
        for i, (label, sol) in enumerate(solutions.items()):
            part = sol.base.inventory[sol.base.inventory["node_id"].isin(nodes)].groupby("day")["cases"].sum()
            ax.plot(part.index, part.values, color=COLORS[i], linestyle=STYLES[i], linewidth=1.7, label=label)
        ax.set_title(tier)
        ax.set_xlabel("Day")
        ax.set_xticks(sorted({1, *range(5, inst.horizon, 5), inst.horizon}))
        ax.set_ylim(bottom=0)
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    axes[0].set_ylabel("End-of-day stock (cases)")
    axes[0].legend(fontsize=8)
    fig.suptitle("Inventory by tier: base case, C = 1.75", x=0.01, ha="left", fontweight="bold", fontsize=12)
    _save(fig, path)


def sweep_figure(sweep, path):
    """Two panels, not two axes: changeovers and total cost as changeover cost scales."""
    _style()
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.2), sharex=True)
    x = sweep["Changeover cost multiplier"]
    axes[0].plot(x, sweep["Changeovers"], color=COLORS[0], marker="o", markersize=5, linewidth=1.8)
    axes[0].set_ylabel("Changeovers over the plan")
    axes[0].set_title("Changeovers fall as they cost more")
    axes[0].set_ylim(bottom=0)
    axes[1].plot(x, sweep["Total cost"], color=COLORS[0], marker="o", markersize=5, linewidth=1.8)
    axes[1].set_ylabel("Total cost (CU)")
    axes[1].set_title("Total cost levels off")
    axes[1].yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    for ax in axes:
        ax.set_xlabel("Multiple of the published changeover cost")
        ax.grid(True, color=GRID)
    _save(fig, path)
