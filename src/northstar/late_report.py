"""Measures for Additional Task 1 (late delivery and churn), computed from a plan's tables alone.

Fill-rate definitions (documented in docs/late_delivery.md):
    on-time fill rate   = cases delivered on their due date / demand
    eventual fill rate  = cases delivered within the 3-day grace period / demand = 1 - lost / demand
The 95% constraint applies to the eventual fill rate, per market over the horizon, as before.
"""
import pandas as pd

COST_GROUPS = [  # (report label, cost keys summed)
    ("Production", ("production",)),
    ("Setup / changeover", ("setup or changeover",)),
    ("Labor / overtime", ("labor", "overtime")),
    ("Transportation", ("transport", "trips", "premium")),
    ("Inventory holding", ("holding",)),
    ("Late delivery", ("late delivery",)),
    ("Expected churn", ("expected churn",)),
    ("Lost sales", ("shortage",)),
]
SERVICE_KEYS = ("late delivery", "expected churn", "shortage")


def delivery_split(inst, base):
    """Demand, delivered by delay and lost, per market and family. Without late delivery, all served cases are on time."""
    demand = pd.Series({(k, f): sum(inst.demand[k, f, t] for t in inst.periods) for k in inst.markets for f in inst.families})
    lost = base.shortages.groupby(["node_id", "product_id"])["shortage"].sum()
    rows = []
    for (k, f), d in demand.items():
        row = {"node_id": k, "product_id": f, "demand": d, "lost": float(lost.get((k, f), 0.0))}
        if base.deliveries is not None:
            part = base.deliveries[(base.deliveries["node_id"] == k) & (base.deliveries["product_id"] == f)]
            for j in range(4):
                row[f"delay_{j}"] = float(part.loc[part["delay"] == j, "cases"].sum())
        else:
            row.update({"delay_0": d - row["lost"], "delay_1": 0.0, "delay_2": 0.0, "delay_3": 0.0})
        rows.append(row)
    return pd.DataFrame(rows)


def _summary(frame):
    d = frame["demand"].sum()
    late = frame[["delay_1", "delay_2", "delay_3"]].sum().sum()
    delivered = frame[["delay_0", "delay_1", "delay_2", "delay_3"]].sum().sum()
    return {
        "Total demand": d, "On time": frame["delay_0"].sum(), "1 day late": frame["delay_1"].sum(), "2 days late": frame["delay_2"].sum(),
        "3 days late": frame["delay_3"].sum(), "Lost": frame["lost"].sum(),
        "On-time fill rate": frame["delay_0"].sum() / d, "Eventual fill rate": delivered / d,
        "Average delay (days, delivered cases)": (frame["delay_1"].sum() + 2 * frame["delay_2"].sum() + 3 * frame["delay_3"].sum()) / delivered if delivered else 0.0,
        "Late cases": late,
    }


def measures(inst, base, objective, costs):
    """One row of headline measures. costs: a plan's full cost dictionary (including setup, labor and trucks)."""
    split = delivery_split(inst, base)
    out = _summary(split)
    groups = {label: sum(costs.get(key, 0.0) for key in keys) for label, keys in COST_GROUPS}
    out.update({f"Cost: {label}": v for label, v in groups.items()})
    out["Total late-delivery penalty"] = costs.get("late delivery", 0.0)
    out["Total expected churn cost"] = costs.get("expected churn", 0.0)
    out["Total lost-sales penalty"] = costs.get("shortage", 0.0)
    out["Total operating cost"] = sum(v for k, v in costs.items() if k not in SERVICE_KEYS and k != "shift_tiebreak")
    out["Total objective"] = objective
    out["Cost parts sum"] = sum(groups.values()) + costs.get("shift_tiebreak", 0.0)
    return out


def breakdowns(inst, base):
    """Market-level and family-level delivery tables."""
    split = delivery_split(inst, base)
    by_market = pd.DataFrame([{"Market": k, **_summary(part)} for k, part in split.groupby("node_id")])
    by_family = pd.DataFrame([{"Family": f, **_summary(part)} for f, part in split.groupby("product_id")])
    return by_market, by_family


def late_by_due_day(base):
    if base.deliveries is None:
        return pd.DataFrame(columns=["due_day", "delay", "cases"])
    late = base.deliveries[(base.deliveries["delay"] > 0) & (base.deliveries["cases"] > 1e-6)]
    return late.groupby(["due_day", "delay"])["cases"].sum().reset_index()
