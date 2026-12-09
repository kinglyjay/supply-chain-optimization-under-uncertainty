"""Charts and summary tables for Layer 2. Every number comes from a solver run."""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from northstar.data.report import BASE, COLORS, MUTED, STYLES, _md_table, _style


def _save(fig, path):
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def capacity_prices_chart(inst, d, path):
    fig, axes = plt.subplots(len(inst.plants), 1, figsize=(10, 5), sharex=True, sharey=True)
    for i, (ax, plant) in enumerate(zip(axes, inst.plants)):
        values = [d["mu"][plant, t] for t in inst.periods]
        ax.bar(inst.periods, values, color=COLORS[i], width=0.72)
        for t, value in zip(inst.periods, values):
            if value > 1e-6:
                ax.annotate(f"{value:,.0f}", (t, value), ha="center", va="bottom", fontsize=9, color=MUTED, xytext=(0, 2), textcoords="offset points")
        ax.set_title(plant)
        ax.set_ylabel("CU per line hour")
        ax.grid(axis="x", visible=False)
    axes[-1].set_xticks(inst.periods)
    axes[-1].set_xlabel("Day")
    fig.suptitle("Shadow price of plant capacity: most days an extra hour is worth nothing", x=0.01, ha="left", fontweight="bold", fontsize=12)
    _save(fig, path)


def sensitivity_chart(experiments, path):
    parameters = list(dict.fromkeys(experiments["parameter"]))
    fig, axes = plt.subplots(3, 2, figsize=(10, 9))
    base = experiments[(experiments["parameter"] == "capacity") & (experiments["factor"] == 1.0)]["total_cost"].iloc[0]
    for ax, parameter in zip(axes.flat, parameters):
        part = experiments[experiments["parameter"] == parameter]
        good = part[part["status"] == "optimal"]
        ax.plot(good["factor"], good["total_cost"] / 1000, color=COLORS[0], marker="o", markersize=4, linewidth=1.8, label="Re-solved")
        ax.plot(part["factor"], part["predicted_first_order"] / 1000, color=COLORS[1], linestyle="--", linewidth=1.5, label="Prediction from base duals")
        for bad in part[part["status"] != "optimal"]["factor"]:
            ax.axvline(bad, color=BASE, linestyle=":", linewidth=1)
        ax.axvline(1.0, color=BASE, linewidth=1)
        ax.set_title(part["label"].iloc[0])
        ax.set_xlabel("Multiplier on base value")
        ax.set_ylabel("Total cost (thousand CU)")
    axes[0, 0].legend(loc="best", fontsize=8)
    fig.suptitle("Sensitivity: re-solved cost against the local prediction. Dotted lines mark infeasible points", x=0.01, ha="left", fontweight="bold", fontsize=12)
    _save(fig, path)


def tornado_chart(swing, path):
    frame = swing.copy()
    frame["reach"] = frame[["minus_10", "plus_10"]].abs().max(axis=1)
    frame = frame.sort_values("reach")
    fig, ax = plt.subplots(figsize=(10, 4))
    y = np.arange(len(frame))
    ax.barh(y + 0.19, frame["minus_10"], height=0.36, color=COLORS[0], label="Parameter 10% lower")
    ax.barh(y - 0.19, frame["plus_10"], height=0.36, color=COLORS[1], hatch="///", edgecolor="#fcfcfb", label="Parameter 10% higher")
    ax.set_yticks(y, frame["Parameter"])
    ax.axvline(0, color=BASE, linewidth=1)
    ax.set_xlabel("Change in optimal total cost (%)")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower right")
    ax.set_title("What moves total cost most: a 10% change in each parameter")
    _save(fig, path)


def envelope_chart(inst, envelope, path):
    fig, axes = plt.subplots(2, 2, figsize=(10, 7), sharex="col")
    for col, plant in enumerate(inst.plants):
        part = envelope[(envelope["plant"] == plant) & (envelope["status"] == "optimal")]
        base_h = inst.line_hours[plant]
        at_base = part.iloc[(part["hours_per_day"] - base_h).abs().argmin()]
        axes[0, col].plot(part["hours_per_day"], part["total_cost"] / 1000, color=COLORS[0], linewidth=2)
        reach = np.array([max(part["hours_per_day"].min(), base_h - 5), min(part["hours_per_day"].max(), base_h + 5)])
        axes[0, col].plot(reach, (at_base["total_cost"] + at_base["slope_from_duals"] * (reach - base_h)) / 1000, color=COLORS[1], linestyle="--", linewidth=1.5, label="Tangent: slope = -sum of shadow prices")
        axes[0, col].scatter([base_h], [at_base["total_cost"] / 1000], color=COLORS[1], zorder=3, s=40)
        axes[0, col].set_title(f"{plant}: optimal cost")
        axes[0, col].set_ylabel("Total cost (thousand CU)")
        axes[1, col].plot(part["hours_per_day"], part["slope_from_duals"], color=COLORS[0], linewidth=2, label="-sum of shadow prices (from HiGHS)")
        axes[1, col].plot(part["hours_per_day"], part["numeric_slope"], color=COLORS[1], linestyle="--", linewidth=1.5, label="Measured slope of the cost curve")
        axes[1, col].axvline(base_h, color=BASE, linewidth=1)
        axes[1, col].set_title(f"{plant}: slope")
        axes[1, col].set_xlabel("Line hours per day")
        axes[1, col].set_xticks(range(4, 25, 2))
        axes[1, col].set_ylabel("CU per daily line hour")
    axes[0, 0].legend(fontsize=8)
    axes[1, 0].legend(fontsize=8)
    fig.suptitle("Envelope theorem: the cost curve's slope equals minus the shadow prices", x=0.01, ha="left", fontweight="bold", fontsize=12)
    _save(fig, path)


def case_value_chart(inst, lam, path):
    groups = {"Plants": inst.plants, "DCs": inst.dcs, "Markets": inst.markets}
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
    for ax, family in zip(axes, inst.families):
        for i, (label, nodes) in enumerate(groups.items()):
            part = lam[(lam["product_id"] == family) & lam["node_id"].isin(nodes)].groupby("day")["value_of_a_case"].mean()
            ax.plot(part.index, part.values, color=COLORS[i], linestyle=STYLES[i], marker="o", markersize=3.5, linewidth=1.5, label=label)
        ax.set_title(family)
        ax.set_xlabel("Day")
        ax.set_xticks(range(1, 22, 2))
    axes[0].set_ylabel("Value of one more case (CU)")
    axes[0].legend()
    fig.suptitle("What one more case is worth, by stage and day. Below zero, more stock would raise cost", x=0.01, ha="left", fontweight="bold", fontsize=12)
    _save(fig, path)


def _experiment_table(experiments, parameter):
    part = experiments[experiments["parameter"] == parameter]
    rows = []
    for r in part.itertuples():
        if r.status != "optimal":
            rows.append((f"{r.factor:g}", r.status, *["-"] * 12))
            continue
        rows.append((f"{r.factor:g}", f"{r.total_cost:,.0f}", f"{r.change_pct:+.2f}%", f"{r.first_order_error_pct:+.2f}%", f"{r.p1_share * 100:.0f}%", f"{r.lost_cases:,.0f}", f"{r.lost_cases_day_1:,.0f}", f"{r.lowest_fill * 100:.1f}%", f"{r.overtime_hours:,.0f}",
                     f"{r.production_plan_changed * 100:.0f}%", f"{r.shipment_plan_changed * 100:.0f}%", f"{r.sum_capacity_price:,.0f}", f"{r.sum_fill_price:,.2f}",
                     f"{int(r.binding_capacity_rows)}/{int(r.binding_storage_rows)}/{int(r.binding_dock_rows)}/{int(r.binding_fill_rows)}"))
    return pd.DataFrame(rows, columns=["Multiplier", "Total cost", "Change", "Prediction error", "P1 share", "Lost cases", "Lost on day 1", "Lowest fill", "Overtime hours", "Production moved", "Shipments moved", "Sum of capacity prices", "Sum of fill prices", "Binding: capacity/storage/dock/fill"])


def write_all(inst, lp, d, checks, values, degeneracy, summary, full, checked, local, experiments, swing, envelope, lam, extras, out):
    out = Path(out)
    figures = out / "figures"
    _style()
    capacity_prices_chart(inst, d, figures / "capacity_shadow_prices.png")
    sensitivity_chart(experiments, figures / "sensitivity_experiments.png")
    tornado_chart(swing, figures / "sensitivity_tornado.png")
    envelope_chart(inst, envelope, figures / "envelope_theorem.png")
    case_value_chart(inst, lam, figures / "case_values.png")

    verification = pd.DataFrame([(n, "PASS" if p else "FAIL", det) for n, p, det in checks], columns=["Check", "Result", "Detail"])
    nonzero = full[full["shadow_price"].abs() > 1e-6].sort_values(["type", "shadow_price"], ascending=[True, False])[["type", "key", "shadow_price", "unit"]]
    nonzero.columns = ["Constraint", "Where", "Shadow price", "Unit"]
    capacity = pd.DataFrame({p: [d["mu"][p, t] for t in inst.periods] for p in inst.plants}, index=inst.periods).rename_axis("Day").reset_index()
    sections = [
        "# Layer 2: duality and sensitivity results", "",
        "Generated by `run_duality.py`. All numbers come from HiGHS runs on the validated base LP. The derivation and interpretation are in `docs/duality.md`.", "",
        "## Primal-dual verification", "", _md_table(verification), "",
        "## Dual objective, term by term", "", "These sum to the primal cost.", "", _md_table(extras["terms"]), "",
        "## How unique is this solution?", "", _md_table(pd.DataFrame(list(degeneracy.items()), columns=["Measure", "Count"])), "",
        "HiGHS's duals compared with those from solving the dual LP separately:", "", _md_table(extras["uniqueness"], "{:,.4f}"), "",
        "Where they differ, both values are valid. The measured one-sided slopes show the kink:", "", _md_table(extras["kinks"], "{:,.3f}"), "",
        "## Is opening stock more than the plan wants?", "", _md_table(extras["opening_stock"].fillna("-"), "{:,.2f}"), "",
        "## What creates the capacity bottleneck?", "", _md_table(extras["causes"]), "",
        "## Envelope theorem at the base case", "", _md_table(extras["envelope_check"], "{:,.3f}"), "",
        "## Lanes: reduced costs", "", "Transport has no limit row in this LP, so its dual information is each lane's reduced cost.", "", _md_table(extras["lanes"], "{:,.3f}"), "",
        "## Shadow price summary", "", _md_table(summary.drop(columns=["Meaning"])), "",
        "## Plant capacity shadow prices (CU per line hour)", "", _md_table(capacity), "",
        "## All non-zero shadow prices on limits", "", _md_table(nonzero), "",
        f"## Shadow prices checked by re-solve", "", f"{len(checked)} checked, {int(checked['matches'].sum())} match. {int(checked['kink_here'].sum())} sit at a kink, where the slope differs either side.", "",
        _md_table(checked[["symbol", "key", "predicted_dZ_dLimit", "measured_left_slope", "measured_right_slope", "matches", "kink_here"]], "{:,.3f}"), "",
        "## Local range against re-solve", "", _md_table(local.drop(columns=[c for c in ["Kind"] if c in local]).fillna("-"), "{:,.3f}"), "",
        "## Sensitivity experiments", "",
    ]
    for parameter, label in experiments[["parameter", "label"]].drop_duplicates().itertuples(index=False):
        sections += [f"### {label}", "", _md_table(_experiment_table(experiments, parameter)), ""]
    sections += ["## 10% swing in each parameter", "", _md_table(swing.rename(columns={"minus_10": "10% lower (% cost)", "plus_10": "10% higher (% cost)"}).fillna("infeasible"), "{:+.2f}"), ""]
    (out / "summary.md").write_text("\n".join(sections), encoding="utf-8", newline="\n")
