"""Scenario module: the 30 scenarios and the two-stage scenario tree.

The scenarios themselves were generated in Task 1 (northstar.data.demand and generate) and are read
here, not re-drawn, so every layer sees the same draws:
    demand     demand_scenarios.csv: forecast x a lognormal error whose spread grows with the horizon
               (sigma(21)/sigma(1) = 1.25, an imposed assumption, D10)
    outages    disruptions.csv: one 2-4 day outage in every 5th scenario, plant hours x 0 (O1-O5)
    weights    probability column, 1/30 each (D12); checked here to sum to 1

The tree has two stages. Stage 1 decisions are taken at the root, before anything is known. All
uncertainty is then revealed at once, before day 1 runs (ruling A12), and each leaf is one scenario.
"""
from dataclasses import dataclass, replace
from pathlib import Path

import pandas as pd

from northstar.data import validate

PROB_TOL = 1e-9


@dataclass(frozen=True)
class Outage:
    plant: str
    start: int
    end: int
    fraction: float  # share of plant hours left during the outage


@dataclass(frozen=True)
class Scenario:
    id: int
    probability: float
    demand: dict  # (market, family, day) -> cases
    outage: Outage = None

    def capacity_fraction(self, plants, periods):
        """(plant, day) -> share of line hours available. 1 everywhere except during the outage."""
        frac = {(p, t): 1.0 for p in plants for t in periods}
        if self.outage:
            for t in range(self.outage.start, self.outage.end + 1):
                frac[self.outage.plant, t] = self.outage.fraction
        return frac


def load_scenarios(root, config, count=None, horizon=None):
    """All scenarios, or the first `count` with probabilities rescaled (the approved 30 -> 20 fallback).

    horizon: keep demand for days 1..horizon only (the 14-day case, H1). Outages must lie inside it."""
    tables = validate.load_tables(Path(root) / config["paths"]["final_dir"])
    demand = tables["demand_scenarios"]
    outages = tables["disruptions"].set_index("scenario_id")
    ids = sorted(int(s) for s in demand["scenario_id"].unique())
    if count is not None:
        ids = ids[:count]
    scenarios = []
    for s in ids:
        rows = demand[demand["scenario_id"] == s]
        probs = rows["probability"].unique()
        if len(probs) != 1:
            raise ValueError(f"Scenario {s} has more than one probability")
        outage = None
        if s in outages.index:
            o = outages.loc[s]
            outage = Outage(str(o["node_id"]), int(o["start_day"]), int(o["end_day"]), float(o["capacity_fraction"]))
        if horizon is not None:
            rows = rows[rows["day"].astype(int) <= horizon]
            if outage is not None and outage.end > horizon:
                raise ValueError(f"Scenario {s}'s outage ends on day {outage.end}, after the {horizon}-day horizon")
        scenarios.append(Scenario(s, float(probs[0]), {(r.node_id, r.product_id, int(r.day)): float(r.demand_cases) for r in rows.itertuples()}, outage))
    total = sum(s.probability for s in scenarios)
    if count is not None:
        scenarios = [replace(s, probability=s.probability / total) for s in scenarios]
        total = 1.0
    if abs(total - 1.0) > PROB_TOL:
        raise ValueError(f"Scenario probabilities sum to {total}, not 1")
    return scenarios


def mean_scenario(scenarios, plants, periods):
    """The expected-value scenario: probability-weighted mean demand, and expected plant hours.

    An outage that removes a plant's hours on a day with probability q leaves 1 - q of them on average.
    """
    keys = scenarios[0].demand.keys()
    demand = {k: sum(s.probability * s.demand[k] for s in scenarios) for k in keys}
    frac = {(p, t): sum(s.probability * s.capacity_fraction(plants, periods)[p, t] for s in scenarios) for p in plants for t in periods}
    return demand, frac


def scenario_instance(inst, scenario):
    """The model instance for one scenario: only demand changes. Plant hours change through capacity_fraction."""
    return replace(inst, demand=dict(scenario.demand))


def tree_table(scenarios):
    """The scenario tree as rows: one root node (stage 1) and one leaf per scenario (stage 2)."""
    rows = [{"node": "root", "stage": 1, "parent": "", "scenario_id": "", "probability": 1.0,
             "information": "Forecasts only. Shifts, workers and regular truck trips are fixed here."}]
    for s in scenarios:
        o = s.outage
        rows.append({"node": f"leaf_{s.id}", "stage": 2, "parent": "root", "scenario_id": s.id, "probability": s.probability,
                     "information": "All demand for days 1-21 and any outage revealed before day 1"
                     + (f"; outage at {o.plant}, days {o.start}-{o.end}" if o else "; no outage")})
    return pd.DataFrame(rows)


def scenario_summary(scenarios, forecast):
    """Per scenario: total demand, its ratio to the forecast, and the outage."""
    total_forecast = sum(forecast.values())
    rows = []
    for s in scenarios:
        total = sum(s.demand.values())
        o = s.outage
        rows.append({"scenario_id": s.id, "probability": s.probability, "total_demand": total, "demand_vs_forecast": total / total_forecast - 1,
                     "outage_plant": o.plant if o else "", "outage_start": o.start if o else None, "outage_days": (o.end - o.start + 1) if o else 0})
    return pd.DataFrame(rows)
