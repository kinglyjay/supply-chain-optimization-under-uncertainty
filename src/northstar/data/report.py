"""Summary statistics, figures and the generated data dictionary."""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .schema import TABLES

COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"]
STYLES = ["-", "--", "-.", ":", (0, (5, 1, 1, 1))]
INK, MUTED, GRID, BASE = "#0b0b0b", "#52514e", "#e1e0d9", "#c3c2b7"
SURFACE = "#fcfcfb"
SCENARIO_LINE = "#b9b7ad"


def _style():
    plt.rcParams.update({
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
        "font.size": 10, "text.color": INK, "axes.labelcolor": MUTED, "axes.edgecolor": BASE,
        "xtick.color": MUTED, "ytick.color": MUTED, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.7,
        "axes.spines.top": False, "axes.spines.right": False, "axes.titlesize": 11, "axes.titleweight": "bold",
        "axes.titlelocation": "left", "legend.frameon": False, "figure.dpi": 150,
    })


def _family_names(t):
    return t["products"].set_index("product_id")["family_name"].to_dict()


def _save(fig, folder, name):
    fig.tight_layout()
    fig.savefig(Path(folder) / name, bbox_inches="tight")
    plt.close(fig)


def figure_weekly_history(t, folder):
    hist = t["demand_history"].merge(t["calendar"][["day", "date"]], on="day")
    hist["date"] = pd.to_datetime(hist["date"])
    names, cities = _family_names(t), t["nodes"].set_index("node_id")["city"].to_dict()
    fig, axes = plt.subplots(2, 1, figsize=(10, 6.4), sharex=True)
    for ax, (product, label) in zip(axes, names.items()):
        part = hist[(hist["product_id"] == product) & (hist["split"] == "train")]
        for i, node in enumerate(sorted(part["node_id"].unique())):
            weekly = part[part["node_id"] == node].set_index("date")["demand_cases"].resample("W").mean().iloc[1:-1]
            ax.plot(weekly.index, weekly.values, color=COLORS[i], linestyle=STYLES[i], linewidth=1.4, label=cities[node])
        ax.set_title(label)
        ax.set_ylabel("Mean cases per day")
        ax.set_ylim(bottom=0)
    axes[0].legend(ncol=5, loc="upper left", bbox_to_anchor=(0, 1.0))
    fig.suptitle("Real M5 demand by market, weekly mean, training period only", x=0.01, ha="left", fontweight="bold", fontsize=12)
    _save(fig, folder, "fig1_weekly_demand_history.png")


def figure_day_of_week(t, dow, folder):
    names, cities = _family_names(t), t["nodes"].set_index("node_id")["city"].to_dict()
    labels = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), sharey=True)
    for ax, (product, label) in zip(axes, names.items()):
        part = dow[dow["product_id"] == product]
        for i, node in enumerate(sorted(part["node_id"].unique())):
            row = part[part["node_id"] == node].sort_values("dow")
            ax.plot(labels, row["dow_index"], color=COLORS[i], linestyle=STYLES[i], marker="o", markersize=4, linewidth=1.4, label=cities[node])
        ax.axhline(1.0, color=BASE, linewidth=1)
        ax.set_title(label)
    axes[0].set_ylabel("Index (1.0 = average day)")
    axes[1].legend(loc="upper center", fontsize=8)
    fig.suptitle("Day-of-week effects, last 364 training days", x=0.01, ha="left", fontweight="bold", fontsize=12)
    _save(fig, folder, "fig2_day_of_week_index.png")


def figure_error_growth(t, curves, folder):
    names = _family_names(t)
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), sharey=True)
    for ax, (product, label) in zip(axes, names.items()):
        part = curves[curves["product_id"] == product]
        ax.plot(part["horizon"], part["empirical_sigma"], color=COLORS[0], marker="o", markersize=4, linewidth=1.4, label="Backtest")
        ax.plot(part["horizon"], part["fitted_sigma"], color=COLORS[1], linestyle="--", linewidth=2, label="Scenario model")
        ax.set_title(label)
        ax.set_xlabel("Forecast horizon (days)")
        ax.set_xticks(range(1, 22, 2))
    top = curves[["empirical_sigma", "fitted_sigma"]].to_numpy().max()
    axes[0].set_ylim(0, top * 1.08)
    axes[0].set_ylabel("Std. dev. of log forecast error")
    axes[0].legend(loc="lower right")
    fig.suptitle("Forecast error by horizon: backtest level is real, model growth is assumed", x=0.01, ha="left", fontweight="bold", fontsize=12)
    _save(fig, folder, "fig3_forecast_error_growth.png")


def figure_scenario_fan(t, folder):
    scen, hist = t["demand_scenarios"], t["demand_history"]
    names = _family_names(t)
    outages = set(t["disruptions"]["scenario_id"])
    fig, axes = plt.subplots(2, 1, figsize=(10, 6.4), sharex=True)
    for ax, (product, label) in zip(axes, names.items()):
        part = scen[scen["product_id"] == product].groupby(["scenario_id", "day"])[["demand_cases", "forecast_cases"]].sum().reset_index()
        for scenario, row in part.groupby("scenario_id"):
            ax.plot(row["day"], row["demand_cases"], color=SCENARIO_LINE, linewidth=0.7, alpha=0.8, label="Scenarios" if scenario == 1 else None)
        mean = part.groupby("day")["demand_cases"].mean()
        forecast = part.groupby("day")["forecast_cases"].first()
        holdout = hist[(hist["product_id"] == product) & (hist["split"] == "holdout")].groupby("day")["demand_cases"].sum()
        ax.plot(forecast.index, forecast.values, color=COLORS[0], linewidth=2, label="Point forecast")
        ax.plot(mean.index, mean.values, color=COLORS[2], linestyle="--", linewidth=1.6, label="Scenario mean")
        ax.plot(holdout.index, holdout.values, color=COLORS[1], marker="o", markersize=4, linewidth=1.4, label="Actual M5 (holdout)")
        ax.set_title(label)
        ax.set_ylabel("Company cases per day")
        ax.set_ylim(bottom=0)
    axes[1].set_xlabel("Horizon day")
    axes[1].set_xticks(range(1, 22))
    axes[0].legend(ncol=4, loc="lower left")
    fig.suptitle(f"Demand scenarios ({scen['scenario_id'].nunique()}) against the unused M5 holdout", x=0.01, ha="left", fontweight="bold", fontsize=12)
    _save(fig, folder, "fig4_demand_scenarios.png")


def figure_network(t, folder):
    nodes = t["nodes"].set_index("node_id")
    lanes = t["lanes"]
    markers = {"plant": ("s", COLORS[1], "Plant"), "dc": ("D", COLORS[0], "Distribution centre"), "market": ("o", COLORS[2], "Market")}
    fig, ax = plt.subplots(figsize=(10, 5.6))
    for lane in lanes.itertuples():
        a, b = nodes.loc[lane.origin_node_id], nodes.loc[lane.dest_node_id]
        style = "-" if lane.lead_time_days == 1 else "--"
        ax.plot([a.longitude, b.longitude], [a.latitude, b.latitude], color=SCENARIO_LINE, linewidth=1, linestyle=style, zorder=1)
    for kind, (marker, color, label) in markers.items():
        part = nodes[nodes["node_type"] == kind]
        ax.scatter(part["longitude"], part["latitude"], marker=marker, s=90, color=color, edgecolor=SURFACE, linewidth=1.5, label=label, zorder=3)
        for node, row in part.iterrows():
            ax.annotate(f"{node} {row['city']}", (row["longitude"], row["latitude"]), xytext=(7, 7), textcoords="offset points", fontsize=9, color=INK)
    ax.plot([], [], color=SCENARIO_LINE, linestyle="-", label="1-day lane")
    ax.plot([], [], color=SCENARIO_LINE, linestyle="--", label="2-day lane")
    ax.set_xlabel("Longitude")
    ax.set_ylabel("Latitude")
    ax.legend(loc="lower left", ncol=2)
    ax.set_title("Assumed network: city locations are project assumptions")
    ax.margins(0.1)
    _save(fig, folder, "fig5_network.png")


def figure_disruptions(t, folder):
    out = t["disruptions"].sort_values("scenario_id")
    color = {node: COLORS[i] for i, node in enumerate(sorted(out["node_id"].unique()))}
    hatch = {node: h for node, h in zip(sorted(out["node_id"].unique()), ["", "///"])}
    fig, ax = plt.subplots(figsize=(10, 3.6))
    labels = []
    for y, row in enumerate(out.itertuples()):
        ax.barh(y, row.duration_days, left=row.start_day - 0.5, color=color[row.node_id], hatch=hatch[row.node_id], edgecolor=SURFACE, height=0.62)
        ax.annotate(f"{row.duration_days} days", (row.end_day + 0.6, y), va="center", fontsize=8, color=MUTED)
        labels.append(f"Scenario {row.scenario_id}")
    for node in color:
        ax.barh([0], [0], color=color[node], hatch=hatch[node], edgecolor=SURFACE, label=f"Plant {node}")
    ax.set_yticks(range(len(out)), labels)
    ax.invert_yaxis()
    ax.set_xlim(0.5, 24)
    ax.set_xticks(range(1, 22))
    ax.set_xlabel("Horizon day")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower right")
    ax.set_title("Assumed plant outages in the scenario set")
    _save(fig, folder, "fig6_disruptions.png")


def _md_table(frame, float_format="{:,.2f}"):
    def show(value):
        if isinstance(value, (float, np.floating)):
            return float_format.format(value)
        return str(value)

    head = "| " + " | ".join(map(str, frame.columns)) + " |"
    rule = "|" + "|".join("---" for _ in frame.columns) + "|"
    rows = ["| " + " | ".join(show(v) for v in row) + " |" for row in frame.itertuples(index=False)]
    return "\n".join([head, rule] + rows)


def write_statistics(t, manifest, config, folder, snap_uplifts, presets=None):
    hist, scen, prod, nodes, lanes = t["demand_history"], t["demand_scenarios"], t["production_params"], t["nodes"], t["lanes"]
    cal = t["calendar"]
    window = hist[(hist["split"] == "train") & (hist["day"] > -364) & (hist["is_closure"] == 0)]
    stats = window.groupby(["node_id", "product_id"])["demand_cases"].agg(["mean", "std", "min", "max"]).reset_index()
    stats["cv"] = stats["std"] / stats["mean"]
    stats.to_csv(Path(folder) / "demand_statistics.csv", index=False, lineterminator="\n")
    stats = stats.rename(columns={"node_id": "Market", "product_id": "Family", "mean": "Mean", "std": "Std. dev.", "min": "Min", "max": "Max", "cv": "CV"})

    horizon = scen[scen["scenario_id"] == 1]
    forecast_total = horizon.groupby(["node_id", "product_id"])["forecast_cases"].sum()
    actual_total = hist[hist["split"] == "holdout"].groupby(["node_id", "product_id"])["demand_cases"].sum()
    mean_total = scen.groupby(["scenario_id", "node_id", "product_id"])["demand_cases"].sum().groupby(["node_id", "product_id"]).mean()
    compare = pd.DataFrame({"Forecast": forecast_total, "Scenario mean": mean_total, "Actual holdout": actual_total}).reset_index()
    compare["Forecast error %"] = (compare["Forecast"] / compare["Actual holdout"] - 1) * 100
    compare = compare.rename(columns={"node_id": "Market", "product_id": "Family"})

    cal_rows = pd.DataFrame(
        [(name, f"{row['max_rows']}") for name, row in {t_.name: {"max_rows": len(t[t_.name])} for t_ in TABLES}.items()],
        columns=["Table", "Rows"],
    )

    calib = pd.DataFrame(manifest["calibration"]).T.reset_index().rename(columns={"index": "Family"})
    calib = calib[["Family", "growth_source", "a", "b", "rho", "empirical_fit_sigma_ratio", "model_sigma_ratio", "mean_bias_log"]]
    for column in calib.columns.drop(["Family", "growth_source"]):
        calib[column] = calib[column].astype(float)

    coverage_rows = []
    daily = scen.groupby(["scenario_id", "node_id", "product_id", "day"])["demand_cases"].sum()
    bounds = daily.groupby(["node_id", "product_id", "day"]).agg(["min", "max"])
    actual = hist[hist["split"] == "holdout"].set_index(["node_id", "product_id", "day"])["demand_cases"]
    inside = (actual >= bounds["min"]) & (actual <= bounds["max"])
    for product, group in inside.groupby("product_id"):
        coverage_rows.append((product, f"{group.mean() * 100:.1f}%", int(group.sum()), len(group)))
    coverage = pd.DataFrame(coverage_rows, columns=["Family", "Actual inside scenario range", "Market-days inside", "Market-days"])

    load = t["production_params"].copy()
    family_mean = window.groupby(["product_id", "day"])["demand_cases"].sum().groupby("product_id").mean()
    forecast_mean = horizon.groupby("product_id")["forecast_cases"].sum() / config["horizon"]["periods"]
    shares = config["production"]["plant_demand_share"]
    load["share"] = load["node_id"].map(shares)
    load["train_hours"] = load["hours_per_case"] * load["product_id"].map(family_mean) * load["share"]
    load["forecast_hours"] = load["hours_per_case"] * load["product_id"].map(forecast_mean) * load["share"]
    capacity = load.groupby(["node_id", "tightness_c"]).agg(H=("line_hours_per_day", "first"), train=("train_hours", "sum"), forecast=("forecast_hours", "sum")).reset_index()
    capacity["Realized C"] = capacity["H"] / capacity["train"]
    capacity["C on horizon forecast"] = capacity["H"] / capacity["forecast"]
    capacity = capacity.rename(columns={"node_id": "Plant", "tightness_c": "C", "H": "Line hours/day", "train": "Train load hours", "forecast": "Forecast load hours"})

    uplift_view = snap_uplifts.pivot(index="node_id", columns="product_id", values="snap_uplift").reset_index().rename(columns={"node_id": "Market"})

    def bias_row(product, label, first, last):
        forecast = horizon[(horizon["product_id"] == product) & horizon["day"].between(first, last)]["forecast_cases"].sum()
        real = hist[(hist["split"] == "holdout") & (hist["product_id"] == product) & hist["day"].between(first, last)]["demand_cases"].sum()
        return (product, label, forecast, real, (forecast / real - 1) * 100)

    bias = pd.DataFrame(
        [bias_row(p, label, a, b) for p in sorted(hist["product_id"].unique()) for label, a, b in (("Days 1-14", 1, 14), ("Days 15-21", 15, 21), ("All 21 days", 1, 21))],
        columns=["Family", "Period", "Forecast", "Actual holdout", "Error %"],
    )

    # Could each plant make one family only? Mean forecast hours vs. line hours, no changeovers.
    special_rows = []
    products = sorted(forecast_mean.index)
    for c_value, group in load.groupby("tightness_c"):
        hours = group.set_index(["node_id", "product_id"])["hours_per_case"]
        line = group.groupby("node_id")["line_hours_per_day"].first()
        for p1_family in products:
            p2_family = [f for f in products if f != p1_family][0]
            u1 = hours[("P1", p1_family)] * forecast_mean[p1_family] / line["P1"]
            u2 = hours[("P2", p2_family)] * forecast_mean[p2_family] / line["P2"]
            special_rows.append((c_value, f"P1={p1_family}, P2={p2_family}", f"{u1 * 100:.0f}%", f"{u2 * 100:.0f}%", "Yes" if max(u1, u2) <= 1 else "No"))
    special = pd.DataFrame(special_rows, columns=["C", "Assignment", "P1 utilization", "P2 utilization", "Capacity allows it"])

    costs = prod.drop_duplicates(["node_id", "product_id"])[["node_id", "product_id", "unit_production_cost", "setup_cost"]].rename(
        columns={"node_id": "Plant", "product_id": "Family", "unit_production_cost": "Unit cost", "setup_cost": "Setup cost"})

    def preset_view(production, inventory, changeover, name):
        plant_h = inventory.set_index(["node_id", "product_id"])["holding_cost_per_case_day"]
        rows = production.drop_duplicates(["node_id", "product_id"])
        tbo = [np.sqrt(2 * r.setup_cost / (plant_h[(r.node_id, r.product_id)] * config["production"]["plant_demand_share"][r.node_id] * family_mean[r.product_id])) for r in rows.itertuples()]
        return (name, f"{inventory['holding_cost_per_case_day'].min():.4f}-{inventory['holding_cost_per_case_day'].max():.4f}",
                f"{rows['setup_cost'].min():,.0f}-{rows['setup_cost'].max():,.0f}", f"{changeover['changeover_cost'].min():,.0f}-{changeover['changeover_cost'].max():,.0f}", f"{min(tbo):.1f}-{max(tbo):.1f}")

    preset_rows = [preset_view(prod, t["inventory_params"], t["changeover"], "Published ranges (base)")]
    if presets and "realistic_costs" in presets:
        r = presets["realistic_costs"]
        preset_rows.append(preset_view(r["production_params"], r["inventory_params"], r["changeover"], "Realistic costs (sensitivity)"))
    cost_compare = pd.DataFrame(preset_rows, columns=["Case", "Holding CU/case-day", "Setup CU", "Changeover CU", "Implied days between setups"])

    error_rows = [("Base (assumed growth)", p, manifest["calibration"][p]["model_sigma_ratio"]) for p in products]
    error_rows += [("Empirical (sensitivity)", p, manifest["calibration"][p]["empirical_fit_sigma_ratio"]) for p in products]
    error_compare = pd.DataFrame(error_rows, columns=["Case", "Family", "sigma(21) / sigma(1)"])

    lane_view = lanes[["lane_id", "road_miles", "lead_time_days", "cost_per_case", "cost_per_trip"]].rename(
        columns={"lane_id": "Lane", "road_miles": "Road miles", "lead_time_days": "Lead days", "cost_per_case": "Per case", "cost_per_trip": "Per trip"})
    out_view = t["disruptions"].rename(columns={"disruption_id": "Outage", "scenario_id": "Scenario", "node_id": "Plant", "start_day": "Start", "duration_days": "Days", "end_day": "End", "capacity_fraction": "Capacity", "probability": "Probability"})
    closures = hist[hist["is_closure"] == 1].merge(cal[["day", "date"]], on="day")["date"].str[5:].value_counts()

    sections = [
        "# Data summary", "",
        "Generated by the pipeline from `data/final`. Cost figures are in cost units (CU).", "",
        "## Table sizes", "", _md_table(cal_rows), "",
        "## Real demand, last 364 training days (cases per day)", "", _md_table(stats), "",
        "## Horizon totals: forecast, scenarios and unused actuals (cases)", "",
        "The actual column is the M5 holdout. It was not used for fitting and is shown only as a check.", "",
        _md_table(compare), "",
        "## Forecast error calibration", "",
        "Log-error variance is `a + b * h`. The mean level and `rho` come from a backtest on training data. "
        "`growth_source = assumed` means the backtest shows less growth than the configured minimum, so growth is a project assumption, not an M5 finding.", "",
        _md_table(calib, "{:.5f}"), "",
        "## Error growth cases", "",
        "The base case's 1.25 is an imposed assumption. The empirical case is the backtest's own fit, using the forecast with SNAP.", "",
        _md_table(error_compare, "{:.3f}"), "",
        "## SNAP uplift by market and family", "",
        "Multiplier on SNAP days, fitted on the last 364 training days.", "",
        _md_table(uplift_view, "{:.3f}"), "",
        "## Forecast bias on the holdout", "",
        "A check only. The forecast was not adjusted using these numbers.", "",
        _md_table(bias), "",
        "## Unit and setup costs (base case)", "", _md_table(costs), "",
        "## Cost cases", "",
        "Implied days between setups is `sqrt(2 x setup / (holding x plant mean daily demand))`, using plant holding cost.", "",
        _md_table(cost_compare), "",
        "## Can plants specialize and avoid changeovers?", "",
        "Mean forecast line hours as a share of line hours if each plant makes one family only. This is a capacity check, not an optimization result: it excludes outages, transport cost and daily peaks.", "",
        _md_table(special), "",
        "## Holdout coverage", "",
        "Share of holdout market-days inside the range of the scenario set. This is a check only; nothing was fitted to it.", "",
        _md_table(coverage), "",
        "## Capacity tightness", "",
        "Realized C divides line hours by training load. The last column uses the horizon forecast. Neither includes changeover time.", "",
        _md_table(capacity), "",
        "## Lanes", "", _md_table(lane_view), "",
        "## Plant outages", "", _md_table(out_view, "{:.4f}"), "",
        f"Total outage probability: {t['disruptions']['probability'].sum():.4f}. Fleet: {int(t['fleet']['fleet_size_trucks'].iloc[0])} trucks against mean need of {manifest['mean_truck_days_need']:.1f} truck-days.", "",
        "## Closure days flagged in training data (market-family rows, by month-day)", "",
        _md_table(closures.rename_axis("Month-day").reset_index(name="Rows")), "",
    ]
    (Path(folder) / "summary_statistics.md").write_text("\n".join(sections), encoding="utf-8", newline="\n")


def write_data_dictionary(t, path):
    def cell(value):
        text = "" if pd.isna(value) else str(value)
        return text.replace("|", "\\|")

    lines = [
        "# Data dictionary", "",
        "Generated from `src/northstar/data/schema.py` and the current CSV files. Do not edit by hand.", "",
        "**Source classes:** REAL is taken directly from M5. DERIVED is calculated from M5 by a documented rule. "
        "PUBLISHED comes from a range or rule read in a paper (see `references.md`). ASSUMED is a provisional project assumption (see `assumptions.md`).", "",
        "**Units:** cases are the scaled demand unit; CU is a synthetic cost unit, except for market prices, which are real M5 USD per case.", "",
        "**Sensitivity presets:** `data/sensitivity/realistic_costs/` replaces `production_params`, `changeover` and `inventory_params`. "
        "`data/sensitivity/empirical_error_growth/` replaces `demand_scenarios`. Both use the same columns as the base files, and in the realistic preset `setup_theta` is the implied ratio.", "",
        "## Table relationships", "", "| Child table | Column | Parent table | Parent column |", "|---|---|---|---|",
    ]
    for table in TABLES:
        for child, parent, parent_col in table.foreign_keys:
            lines.append(f"| {table.name} | {child} | {parent} | {parent_col} |")
    for number, table in enumerate(TABLES, 1):
        frame = t[table.name]
        lines += [
            "", f"## {number}. {table.filename}", "",
            f"**Grain:** {table.grain}. **Rows:** {len(frame):,}.  ",
            f"**Primary key:** `{', '.join(table.primary_key)}`.  ",
            "**Foreign keys:** " + (", ".join(f"`{c}` → `{p}.{pc}`" for c, p, pc in table.foreign_keys) or "none") + ".  ",
            f"**Relationships:** {table.relationships or 'None beyond the keys above.'}", "",
            "| Column | Type | Unit | Source | Description |", "|---|---|---|---|---|",
        ]
        lines += [f"| `{c.name}` | {c.dtype} | {c.unit} | {c.source} | {c.description}{' (may be blank)' if c.nullable else ''} |" for c in table.columns]
        lines += ["", "Example rows:", "", "| " + " | ".join(table.column_names) + " |", "|" + "---|" * len(table.columns)]
        sample = frame.tail(2) if table.name == "calendar" else frame.head(2)
        lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in sample[table.column_names].itertuples(index=False)]
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def build_all(t, manifest, config, curves, dow, snap_uplifts, presets, summary_dir, docs_dir):
    summary_dir, docs_dir = Path(summary_dir), Path(docs_dir)
    (summary_dir / "figures").mkdir(parents=True, exist_ok=True)
    docs_dir.mkdir(parents=True, exist_ok=True)
    _style()
    figures = summary_dir / "figures"
    figure_weekly_history(t, figures)
    figure_day_of_week(t, dow, figures)
    figure_error_growth(t, curves, figures)
    figure_scenario_fan(t, figures)
    figure_network(t, figures)
    figure_disruptions(t, figures)
    write_statistics(t, manifest, config, summary_dir, snap_uplifts, presets)
    write_data_dictionary(t, docs_dir / "data_dictionary.md")
