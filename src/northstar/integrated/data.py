"""Data module: the workforce and fleet numbers Layer 5 adds to the LP instance and setup data."""
from dataclasses import dataclass
from pathlib import Path

from northstar.data import validate


@dataclass(frozen=True)
class ResourceData:
    shifts: list  # shift ids, in order
    shift_hours: dict  # (plant, shift) -> hours, G
    crew: dict  # plant -> workers needed while the line runs, rho
    max_workers: dict  # (plant, shift) -> W_max
    regular_rate: dict  # plant -> CU per worker-hour
    available: dict  # (plant, shift, day) -> 1 if the shift may open that day
    truck_capacity: float  # cases per truck, kappa
    fleet_size: int  # owned trucks, N_bar
    max_extra: int  # premium trucks per day, e_bar
    premium_cost: float  # CU per premium truck per day, theta
    trip_cost: dict  # lane -> CU per trip
    handling: dict  # lane -> CU per case moved (the part of transport cost that isn't the trip)


def load_resources(root, config, inst):
    """Read labor, fleet, lanes and calendar from data/final. No preset changes these tables."""
    tables = validate.load_tables(Path(root) / config["paths"]["final_dir"])
    labor = tables["labor"]
    calendar = tables["calendar"].query("period == 'horizon'").set_index("day")
    dow = {int(d): int(calendar.loc[d, "dow"]) for d in calendar.index}  # 0 = Monday
    available = {}
    for r in labor.itertuples():
        mask = str(r.available_mask).zfill(7)
        for t in inst.periods:
            available[r.node_id, int(r.shift_id), t] = int(mask[dow[t]])
    fleet = tables["fleet"].iloc[0]
    lanes = tables["lanes"]
    return ResourceData(
        shifts=sorted(int(s) for s in labor["shift_id"].unique()),
        shift_hours={(r.node_id, int(r.shift_id)): float(r.shift_hours) for r in labor.itertuples()},
        crew={r.node_id: float(r.crew_size) for r in labor.itertuples()},
        max_workers={(r.node_id, int(r.shift_id)): int(r.max_workers) for r in labor.itertuples()},
        regular_rate={r.node_id: float(r.regular_rate) for r in labor.itertuples()},
        available=available,
        truck_capacity=float(fleet["truck_capacity_cases"]),
        fleet_size=int(fleet["fleet_size_trucks"]),
        max_extra=int(fleet["max_extra_trucks_per_day"]),
        premium_cost=float(fleet["premium_cost_per_truck_day"]),
        trip_cost=dict(zip(lanes["lane_id"], lanes["cost_per_trip"].astype(float))),
        handling=dict(zip(lanes["lane_id"], lanes["cost_per_case"].astype(float))),
    )
