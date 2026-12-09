"""Charts for Layer 6: the scenarios, and the comparison of EV, EEV, SP and WS."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from northstar.data.report import COLORS, INK, STYLES
from northstar.milp.reporting import _style

fmt = matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}")


def _save(fig, path):
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def demand_fan(demand_scenarios, path):
    """Total demand per day: forecast, every scenario, and the 10-90% band. The band widens with the horizon."""
    _style()
    d = demand_scenarios.groupby(["scenario_id", "day"])[["demand_cases", "forecast_cases"]].sum().reset_index()
    wide = d.pivot(index="day", columns="scenario_id", values="demand_cases")
    forecast = d[d["scenario_id"] == d["scenario_id"].min()].set_index("day")["forecast_cases"]
    fig, ax = plt.subplots(figsize=(10.5, 4))
    for col in wide.columns:
        ax.plot(wide.index, wide[col], color=COLORS[1], linewidth=0.6, alpha=0.35)
    ax.fill_between(wide.index, wide.quantile(0.1, axis=1), wide.quantile(0.9, axis=1), color=COLORS[1], alpha=0.18, label="10-90% of scenarios")
    ax.plot(forecast.index, forecast.values, color=INK, linewidth=2, label="Forecast")
    ax.set_xlabel("Day")
    ax.set_ylabel("Cases, all markets and families")
    ax.yaxis.set_major_formatter(fmt)
    ax.set_title("Demand scenarios: forecast error widens with the horizon")
    ax.legend(frameon=False)
    _save(fig, path)


def error_growth(demand_scenarios, path):
    _style()
    s = demand_scenarios.groupby("day")["error_sigma_log"].mean()
    fig, ax = plt.subplots(figsize=(7, 3.2))
    ax.plot(s.index, s.values, color=COLORS[0], linewidth=2, marker="o", markersize=3)
    ax.set_xlabel("Days ahead")
    ax.set_ylabel("Forecast error spread (log sigma)")
    ax.set_title(f"Error spread, day 21 / day 1 = {s.iloc[-1] / s.iloc[0]:.3f} (imposed assumption D10)")
    _save(fig, path)


def outage_timeline(scenarios, plants, horizon, path):
    _style()
    fig, ax = plt.subplots(figsize=(10.5, 0.24 * len(scenarios) + 1.4))
    for i, s in enumerate(scenarios):
        ax.plot([1, horizon], [i, i], color="#e6e5e1", linewidth=1)
        if s.outage:
            c = COLORS[plants.index(s.outage.plant) % len(COLORS)]
            ax.barh(i, s.outage.end - s.outage.start + 1, left=s.outage.start - 0.5, height=0.7, color=c)
            ax.text(s.outage.end + 0.7, i, f"{s.outage.plant}, {s.outage.end - s.outage.start + 1} days", va="center", fontsize=7.5, color=INK)
    ax.set_yticks(range(len(scenarios)), [str(s.id) for s in scenarios], fontsize=7)
    ax.set_xlim(0.5, horizon + 3)
    ax.set_xlabel("Day")
    ax.set_ylabel("Scenario")
    ax.invert_yaxis()
    ax.set_title("Plant outages: one 2-4 day outage in every 5th scenario")
    _save(fig, path)


def value_chart(vals, path):
    """EV, EEV, SP and WS with their proven ranges, and VSS and EVPI marked between them."""
    _style()
    names = ["WS", "SP", "EEV", "EV"]
    labels = ["WS\n(perfect information)", "SP\n(stochastic plan)", "EEV\n(EV plan, real scenarios)", "EV\n(average scenario only)"]
    pts = [vals[n] for n in names]
    lows = [vals[f"{n} lower bound"] for n in names]
    fig, ax = plt.subplots(figsize=(9, 3.8))
    for i, (p, lo) in enumerate(zip(pts, lows)):
        ax.barh(i, p, color=COLORS[i % len(COLORS)], height=0.55)
        ax.plot([lo, p], [i, i], color=INK, linewidth=2.2, solid_capstyle="butt")
        ax.text(p, i, f"  {p:,.0f}", va="center", fontsize=8.5, color=INK)
    span = max(pts) - min(min(lows), min(pts))
    ax.set_xlim(min(min(lows), min(pts)) - 0.3 * span, max(pts) + 0.25 * span)
    ax.set_yticks(range(len(names)), labels)
    ax.xaxis.set_major_formatter(fmt)
    ax.set_xlabel("Expected cost (CU); black line = proven range")
    ax.set_title(f"VSS = EEV - SP = {vals['VSS']:,.0f}    EVPI = SP - WS = {vals['EVPI']:,.0f}")
    _save(fig, path)


def scenario_costs(tables, path):
    """Each scenario's cost under the EEV plan, the SP plan and perfect information."""
    _style()
    fig, ax = plt.subplots(figsize=(10.5, 4))
    for i, (name, t) in enumerate(tables.items()):
        ax.plot(t["Scenario"], t["Total"], color=COLORS[i], linestyle=STYLES[i], marker="o", markersize=3.5, linewidth=1.4, label=name)
    out = tables[next(iter(tables))]
    for sid in out.loc[out["Outage"] != "", "Scenario"]:
        ax.axvline(sid, color="#e6e5e1", linewidth=6, zorder=0)
    ax.set_xlabel("Scenario (grey bands: outage scenarios)")
    ax.set_ylabel("Cost (CU)")
    ax.yaxis.set_major_formatter(fmt)
    ax.legend(frameon=False)
    ax.set_title("Cost in each scenario")
    _save(fig, path)


def cost_parts(expected, path):
    """Expected cost by part for each plan."""
    _style()
    frame = pd.DataFrame(expected).T
    parts = [c for c in frame.columns if c not in ("Total", "Lost cases", "Late cases", "Overtime hours", "Extra trips", "Premium truck-days") and frame[c].abs().max() > 1]
    fig, ax = plt.subplots(figsize=(10.5, 0.7 * len(frame) + 1.8))
    left = np.zeros(len(frame))
    palette = COLORS + ["#008300", "#6250d6", "#e34948", "#52514e", "#b7791f", "#2c7a7b"]
    for i, c in enumerate(parts):
        ax.barh(range(len(frame)), frame[c], left=left, color=palette[i % len(palette)], label=c, height=0.58, edgecolor="#fcfcfb", linewidth=0.8)
        left += frame[c].to_numpy()
    ax.set_yticks(range(len(frame)), frame.index)
    ax.xaxis.set_major_formatter(fmt)
    ax.legend(frameon=False, fontsize=7.5, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.18))
    ax.set_title("Expected cost by part")
    _save(fig, path)
