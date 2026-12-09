"""Charts for the 21-day vs 14-day comparative report (tools/build_h14_report.py). Static PNGs for print.

Palette: the reference categorical theme, slots 1-3 in fixed order (21 days = blue, 14 days = orange, third = aqua),
documented as validated for light mode in the dataviz palette. Aqua is below 3:1 on white, so every chart carries
direct labels or sits next to its data table. One y-axis per panel; measures of different scale get their own panel.
"""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

BLUE, ORANGE, AQUA = "#2a78d6", "#eb6834", "#1baf7a"
H = {21: BLUE, 14: ORANGE}
INK, INK2, GRID, SURF = "#0b0b0b", "#52514e", "#e6e4dd", "#ffffff"
SEQ = ["#cde2fb", "#86b6ef", "#3987e5", "#1c5cab", "#0d366b"]  # blue ramp, light -> dark (ordinal levels)


def style():
    plt.rcParams.update({
        "font.family": "Segoe UI", "font.size": 8.5, "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
        "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True,
        "axes.titleweight": "bold", "axes.titlesize": 9.5, "axes.titlelocation": "left", "legend.frameon": False, "figure.dpi": 160, "savefig.facecolor": SURF,
    })


def save(fig, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def grouped(ax, labels, series, fmt="{:.1f}", label_every=True, width=0.38):
    """series: [(name, values, color)]. Bars with a 2px gap; values labelled above (selective: label_every)."""
    x = np.arange(len(labels))
    n = len(series)
    for i, (name, vals, col) in enumerate(series):
        pos = x + (i - (n - 1) / 2) * width
        bars = ax.bar(pos, vals, width=width * 0.94, color=col, label=name, edgecolor=SURF, linewidth=1.2)
        if label_every:
            for b, v in zip(bars, vals):
                if pd.notna(v):
                    ax.annotate(fmt.format(v), (b.get_x() + b.get_width() / 2, b.get_height() if v >= 0 else 0), xytext=(0, 2), textcoords="offset points",
                                ha="center", va="bottom", fontsize=7, color=INK2)
    ax.set_xticks(x, labels)
    ax.grid(axis="x", visible=False)


def demand_profile(scen, cut, path):
    style()
    day = scen.groupby(["scenario_id", "day"])["demand_cases"].sum().unstack(0)
    fc = scen[scen["scenario_id"] == scen["scenario_id"].min()].groupby("day")["forecast_cases"].sum()
    fig, ax = plt.subplots(figsize=(8.6, 3.0))
    ax.fill_between(day.index, day.quantile(0.1, axis=1), day.quantile(0.9, axis=1), color=SEQ[0], label="Scenarios, 10-90% band")
    ax.plot(fc.index, fc.values, color=BLUE, linewidth=2, label="Forecast (total, all markets and families)")
    ax.axvline(cut + 0.5, color=ORANGE, linewidth=2)
    ax.annotate(f"14-day horizon ends after day {cut}", (cut + 0.6, ax.get_ylim()[1] * 0.98), color=INK, fontsize=8, va="top")
    ax.set_xlabel("Day")
    ax.set_ylabel("Cases per day")
    ax.set_xticks(range(1, 22, 2))
    ax.set_title("Demand over the 21 days: the 14-day case keeps days 1-14 of exactly the same data")
    ax.legend(loc="lower left", fontsize=7.5)
    return save(fig, path)


def stacked_two(cats, rows, colors, title, ylabel, path, fmt="{:.2f}"):
    """rows: {bar label: [values per category]}; stacked bars, one per label, totals labelled."""
    style()
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    labels = list(rows)
    bottom = np.zeros(len(labels))
    for j, c in enumerate(cats):
        vals = np.array([rows[l][j] for l in labels])
        ax.bar(labels, vals, bottom=bottom, color=colors[j], label=c, width=0.5, edgecolor=SURF, linewidth=1.5)
        bottom += vals
    for i, t in enumerate(bottom):
        ax.annotate(fmt.format(t), (i, t), xytext=(0, 2), textcoords="offset points", ha="center", va="bottom", fontsize=7.5, color=INK)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.grid(axis="x", visible=False)
    ax.legend(fontsize=7.5, loc="upper left", bbox_to_anchor=(1.0, 1.0))
    return save(fig, path)


def bars_by_horizon(labels, v21, v14, title, ylabel, path, fmt="{:.1f}", figsize=(8.4, 3.0), zero=True):
    style()
    fig, ax = plt.subplots(figsize=figsize)
    grouped(ax, labels, [("21 days", v21, BLUE), ("14 days", v14, ORANGE)], fmt)
    if zero:
        ax.axhline(0, color=INK2, linewidth=0.8)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.legend(fontsize=7.5)
    return save(fig, path)


def shadow_by_day(prices, path):
    """prices: {days: series indexed by day of capacity shadow price summed over plants}. x = days before the end."""
    style()
    fig, ax = plt.subplots(figsize=(8.4, 2.8))
    w = 0.4
    for i, (days, s) in enumerate(prices.items()):
        x = np.array(s.index) - days
        ax.bar(x + (i - 0.5) * w, s.values, width=w * 0.94, color=H[days], label=f"{days} days", edgecolor=SURF, linewidth=1.0)
    ax.set_xlabel("Day relative to the last day of the plan (0 = last day)")
    ax.set_ylabel("CU per line hour (both plants)")
    ax.set_title("Capacity shadow prices: identical on both horizons, always just before the end")
    ax.set_xticks(range(-20, 1, 2))
    ax.grid(axis="x", visible=False)
    ax.legend(fontsize=7.5)
    return save(fig, path)


def scatter_size_time(rows, path):
    """rows: [(label, days, variables, seconds)] for the revised simplex."""
    style()
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    for label, days, v, sec in rows:
        ax.scatter(v, sec, s=44, color=H[days], edgecolor=SURF, linewidth=1.5, zorder=3)
        ax.annotate(f"{label} ({days} d)", (v, sec), xytext=(5, 3), textcoords="offset points", fontsize=7, color=INK2)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Variables (log scale)")
    ax.set_ylabel("Seconds, revised simplex (log)")
    ax.set_title("From-scratch revised simplex: time grows faster than size")
    return save(fig, path)


def interval_points(panels, path, ylabel, title):
    """panels: {title: [(label, value, lower_bound or None)]} - one panel per horizon, shared y."""
    style()
    fig, axes = plt.subplots(1, len(panels), figsize=(8.6, 3.0), sharey=True)
    for ax, (ptitle, pts) in zip(np.atleast_1d(axes), panels.items()):
        col = BLUE if ptitle.startswith("21") else ORANGE
        for i, (lab, v, lb) in enumerate(pts):
            if lb is not None and pd.notna(lb):
                ax.plot([i, i], [lb, v], color=col, linewidth=2, alpha=0.45)
                ax.scatter([i], [lb], marker="_", s=120, color=col)
            ax.scatter([i], [v], s=40, color=col, edgecolor=SURF, linewidth=1.5, zorder=3)
            ax.annotate(f"{v:.3f}", (i, v), xytext=(6, 0), textcoords="offset points", fontsize=7, color=INK2, va="center")
        ax.set_xticks(range(len(pts)), [p[0] for p in pts], fontsize=7.5)
        ax.set_title(ptitle)
        ax.grid(axis="x", visible=False)
        ax.set_xlim(-0.5, len(pts) - 0.3)
    np.atleast_1d(axes)[0].set_ylabel(ylabel)
    fig.suptitle(title, x=0.01, ha="left", fontweight="bold", fontsize=9.5)
    return save(fig, path)


def frontier(panels, path):
    """panels: {title: (candidates frame, chosen names)} expected vs CVaR95, one panel per horizon (scales differ)."""
    style()
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 3.1))
    for ax, (ptitle, (cand, chosen)) in zip(axes, panels.items()):
        col = BLUE if ptitle.startswith("21") else ORANGE
        ax.scatter(cand["expected"], cand["cvar"], s=22, color=GRID, edgecolor=INK2, linewidth=0.6, label="Candidate plans", zorder=2)
        sel = cand[cand["name"].isin(chosen)]
        ax.scatter(sel["expected"], sel["cvar"], s=60, color=col, edgecolor=SURF, linewidth=1.5, label="Chosen for some lambda", zorder=3)
        for k, r in enumerate(sel.sort_values("expected").itertuples()):
            ax.annotate(r.name.replace(" plan", ""), (r.expected, r.cvar), xytext=(6, 4 if k % 2 == 0 else -10), textcoords="offset points", fontsize=6.8, color=INK2)
        ax.set_xlabel("Expected cost (CU)")
        ax.set_title(ptitle)
        ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v/1000:,.0f}k"))
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v/1000:,.0f}k"))
    axes[0].set_ylabel("CVaR 95% (CU)")
    axes[0].legend(fontsize=7, loc="upper right")
    fig.suptitle("Task 8: expected cost against tail cost for every candidate plan (lower-left is better)", x=0.01, ha="left", fontweight="bold", fontsize=9.5)
    return save(fig, path)


def rolling_panels(data, path):
    """data: {days: frame with Experiment, Policy, value} -> cost per case of demand, one panel per horizon, shared y."""
    style()
    pols = [("Rolling horizon", BLUE), ("One-shot", ORANGE), ("Siloed rules", AQUA)]
    fig, axes = plt.subplots(1, 2, figsize=(8.8, 3.1), sharey=True)
    for ax, (days, t) in zip(axes, data.items()):
        exps = list(dict.fromkeys(t["Experiment"]))
        x = np.arange(len(exps))
        w = 0.27
        for i, (p, c) in enumerate(pols):
            vals = [t[(t.Experiment == e) & (t.Policy == p)]["value"].iloc[0] for e in exps]
            ax.bar(x + (i - 1) * w, vals, width=w * 0.94, color=c, label=p, edgecolor=SURF, linewidth=1.0)
        ax.set_xticks(x, exps)
        ax.set_title(f"{days} days")
        ax.grid(axis="x", visible=False)
    axes[0].set_ylabel("Realized cost per case of demand (CU)")
    axes[0].legend(fontsize=7)
    fig.suptitle("Task 9: realized cost of each policy on the same simulated months", x=0.01, ha="left", fontweight="bold", fontsize=9.5)
    return save(fig, path)


def ss_policy(data, path):
    """data: {days: frame day, s, S}."""
    style()
    fig, ax = plt.subplots(figsize=(8.4, 2.9))
    for days, t in data.items():
        ax.step(t["day"], t["S"], where="mid", color=H[days], linewidth=2, label=f"S, {days} days")
        ax.step(t["day"], t["s"], where="mid", color=H[days], linewidth=1.2, linestyle="--", label=f"s, {days} days")
    ax.set_xlabel("Day")
    ax.set_ylabel("Cases at D2 (Food)")
    ax.set_xticks(range(1, 22, 2))
    ax.set_title("Task 10: optimal (s, S) policy by day - same shape, the 14-day plan simply ends sooner")
    ax.legend(fontsize=7, ncol=4, loc="lower center")
    return save(fig, path)


def summary_ladder(labels, v21, v14, path):
    style()
    fig, ax = plt.subplots(figsize=(8.8, 3.3))
    y = np.arange(len(labels))
    ax.barh(y + 0.2, v21, height=0.38, color=BLUE, label="21 days", edgecolor=SURF)
    ax.barh(y - 0.2, v14, height=0.38, color=ORANGE, label="14 days", edgecolor=SURF)
    for i, (a, b) in enumerate(zip(v21, v14)):
        ax.annotate(f"{a:.2f}", (a, i + 0.2), xytext=(3, 0), textcoords="offset points", va="center", fontsize=7, color=INK2)
        ax.annotate(f"{b:.2f}", (b, i - 0.2), xytext=(3, 0), textcoords="offset points", va="center", fontsize=7, color=INK2)
    ax.set_yticks(y, labels)
    ax.invert_yaxis()
    ax.set_xlabel("Cost per case of forecast demand (CU)")
    ax.set_title("Every layer, both horizons, on one scale: cost per case of demand")
    ax.grid(axis="y", visible=False)
    ax.legend(fontsize=7.5, loc="upper right")
    return save(fig, path)


def register_levels(frame, path):
    """frame: rows = group, columns = levels A-E (counts). Ordinal levels -> one blue ramp, dark = stronger evidence."""
    style()
    fig, ax = plt.subplots(figsize=(8.4, 3.4))
    left = np.zeros(len(frame))
    names = {"A": "A real M5 data", "B": "B published source", "C": "C outside benchmark", "D": "D internal checks only", "E": "E judgement"}
    ramp = {"A": SEQ[4], "B": SEQ[3], "C": SEQ[2], "D": SEQ[1], "E": SEQ[0]}
    for lev in "ABCDE":
        vals = frame.get(lev, pd.Series(0, index=frame.index)).to_numpy()
        ax.barh(frame.index, vals, left=left, color=ramp[lev], label=names[lev], edgecolor=SURF, linewidth=1.2)
        left += vals
    for i, t in enumerate(left):
        ax.annotate(f"{int(t)}", (t, i), xytext=(3, 0), textcoords="offset points", va="center", fontsize=7, color=INK2)
    ax.invert_yaxis()
    ax.set_xlabel("Assumptions")
    ax.set_title("The assumption register: how each assumption is supported")
    ax.grid(axis="y", visible=False)
    ax.legend(fontsize=7, loc="lower right")
    return save(fig, path)
