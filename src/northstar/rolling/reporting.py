"""Charts for Task 9: the three policies across the five experiments."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from northstar.data.report import COLORS, INK, STYLES
from northstar.milp.reporting import _style

fmt = matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}")
ORDER = ["Rolling horizon", "One-shot", "Siloed rules"]


def _bars(summary, column, path, title, ylabel, percent=False):
    _style()
    exps = list(dict.fromkeys(summary["Experiment"]))
    pols = [p for p in ORDER if p in set(summary["Policy"])]
    x = np.arange(len(exps))
    w = 0.8 / len(pols)
    fig, ax = plt.subplots(figsize=(10, 4))
    for i, p in enumerate(pols):
        vals = [float(summary[(summary["Experiment"] == e) & (summary["Policy"] == p)][column].iloc[0]) for e in exps]
        ax.bar(x + (i - (len(pols) - 1) / 2) * w, [v * 100 for v in vals] if percent else vals, w, color=COLORS[i], label=p)
    ax.set_xticks(x, exps)
    ax.set_ylabel(ylabel)
    if not percent:
        ax.yaxis.set_major_formatter(fmt)
    ax.set_title(title)
    ax.legend(frameon=False, ncol=3)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def comparison_charts(summary, folder):
    _bars(summary, "Total realized cost", folder / "total_cost.png", "Total realized cost by experiment", "CU")
    _bars(summary, "Fill rate (eventual)", folder / "fill_rate.png", "Eventual fill rate by experiment", "%", percent=True)
    _bars(summary, "Lost sales (cases)", folder / "lost_sales.png", "Lost sales by experiment", "Cases")


def daily_chart(results, path):
    """Cumulative realized cost through the month, one panel per experiment."""
    _style()
    exps = list(results)
    fig, axes = plt.subplots(1, len(exps), figsize=(3.2 * len(exps), 3.4), sharey=True)
    axes = np.atleast_1d(axes)
    for ax, e in zip(axes, exps):
        for i, p in enumerate([p for p in ORDER if p in results[e]]):
            days = results[e][p][0].days
            costs = np.cumsum([sum(d[k] for k in ("production", "changeover", "labor", "overtime", "handling", "trips", "premium", "holding", "late", "churn", "lost_sales")) for d in days])
            ax.plot([d["day"] for d in days], costs, color=COLORS[i], linestyle=STYLES[i], linewidth=1.6, label=p)
        ax.set_title(e, fontsize=10)
        ax.set_xlabel("Day")
        ax.yaxis.set_major_formatter(fmt)
    axes[0].set_ylabel("Cumulative cost (CU)")
    axes[0].legend(frameon=False, fontsize=7.5)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
