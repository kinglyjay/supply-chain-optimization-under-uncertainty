"""Results extraction module: copy the solved model into plain tables."""
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import pyomo.environ as pyo


@dataclass
class Solution:
    """A solution as plain tables, so the validator never needs the Pyomo model."""

    production: pd.DataFrame  # node_id, product_id, day, cases, line_hours
    shipments: pd.DataFrame  # lane_id, origin, dest, product_id, ship_day, arrival_day, cases
    inventory: pd.DataFrame  # node_id, product_id, day, cases
    shortages: pd.DataFrame  # node_id, product_id, day, demand, shortage
    overtime: pd.DataFrame  # node_id, day, hours
    costs: dict
    objective: float
    status: str
    deliveries: pd.DataFrame = None  # late delivery only: node_id, product_id, due_day, delay, delivery_day, cases


def extract(model, inst, report):
    tables = extract_tables(model, inst)
    costs = {
        "production": pyo.value(model.cost_production),
        "holding": pyo.value(model.cost_holding),
        "transport": pyo.value(model.cost_transport),
        "shortage": pyo.value(model.cost_shortage),
        "overtime": pyo.value(model.cost_overtime),
        "late delivery": pyo.value(model.cost_late),
        "expected churn": pyo.value(model.cost_churn),
    }
    return Solution(tables.production, tables.shipments, tables.inventory, tables.shortages, tables.overtime, costs, report.objective, report.status, deliveries_table(model, inst))


@dataclass
class _Tables:
    production: pd.DataFrame
    shipments: pd.DataFrame
    inventory: pd.DataFrame
    shortages: pd.DataFrame
    overtime: pd.DataFrame


def extract_tables(model, inst):
    value = pyo.value
    production = pd.DataFrame(
        [(p, f, t, value(model.make[p, f, t]), inst.hours_per_case[p, f] * value(model.make[p, f, t]))
         for p in inst.plants for f in inst.families for t in inst.periods],
        columns=["node_id", "product_id", "day", "cases", "line_hours"],
    )
    shipments = pd.DataFrame(
        [(a, inst.lanes[a].origin, inst.lanes[a].dest, f, t, t + inst.lanes[a].lead_time, value(model.ship[a, f, t]))
         for a, f, t in model.ship.index_set()],
        columns=["lane_id", "origin", "dest", "product_id", "ship_day", "arrival_day", "cases"],
    )
    inventory = pd.DataFrame(
        [(n, f, t, value(model.stock[n, f, t])) for n in inst.stock_nodes for f in inst.families for t in inst.periods],
        columns=["node_id", "product_id", "day", "cases"],
    )
    shortages = pd.DataFrame(
        [(k, f, t, inst.demand[k, f, t], value(model.short[k, f, t])) for k in inst.markets for f in inst.families for t in inst.periods],
        columns=["node_id", "product_id", "day", "demand", "shortage"],
    )
    overtime_rows = []
    if inst.options.overtime:
        overtime_rows = [(p, t, value(model.overtime[p, t])) for p in inst.plants for t in inst.periods]
    overtime = pd.DataFrame(overtime_rows, columns=["node_id", "day", "hours"])
    return _Tables(production, shipments, inventory, shortages, overtime)


def deliveries_table(model, inst):
    """Late delivery only: how each market's demand was handed over, by due day and days late."""
    if not inst.options.late_delivery:
        return None
    rows = [(k, f, d, j, d + j, max(pyo.value(model.deliver[k, f, d, j]), 0.0)) for k, f, d, j in model.deliver.index_set()]
    return pd.DataFrame(rows, columns=["node_id", "product_id", "due_day", "delay", "delivery_day", "cases"])


def fill_rates(solution):
    """Fill rate by market and family, and by market across both families."""
    frame = solution.shortages
    by_pair = frame.groupby(["node_id", "product_id"])[["demand", "shortage"]].sum().reset_index()
    by_pair["fill_rate"] = 1 - by_pair["shortage"] / by_pair["demand"]
    by_market = frame.groupby("node_id")[["demand", "shortage"]].sum().reset_index()
    by_market["fill_rate"] = 1 - by_market["shortage"] / by_market["demand"]
    return by_pair, by_market


def clean(frame, column="cases", tolerance=1e-7):
    """Replace solver round-off such as 1e-12 with zero, for reporting only."""
    frame = frame.copy()
    frame.loc[frame[column].abs() < tolerance, column] = 0.0
    return frame


def write_tables(solution, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    clean(solution.production).round(4).to_csv(folder / "production_schedule.csv", index=False, lineterminator="\n")
    clean(solution.shipments).round(4).to_csv(folder / "shipment_schedule.csv", index=False, lineterminator="\n")
    clean(solution.inventory).round(4).to_csv(folder / "inventory_trajectories.csv", index=False, lineterminator="\n")
    clean(solution.shortages, "shortage").round(4).to_csv(folder / "market_shortages.csv", index=False, lineterminator="\n")
    by_pair, by_market = fill_rates(solution)
    by_pair.round(6).to_csv(folder / "fill_rate_by_market_family.csv", index=False, lineterminator="\n")
    by_market.round(6).to_csv(folder / "fill_rate_by_market.csv", index=False, lineterminator="\n")
    if not solution.overtime.empty:
        clean(solution.overtime, "hours").round(4).to_csv(folder / "overtime_schedule.csv", index=False, lineterminator="\n")
    if solution.deliveries is not None:
        clean(solution.deliveries).round(4).to_csv(folder / "deliveries.csv", index=False, lineterminator="\n")
