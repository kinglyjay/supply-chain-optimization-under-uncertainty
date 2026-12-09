"""Data-loading module: turn the project's CSV files into one LP instance.

An LPInstance holds plain Python dictionaries and has no Pyomo in it. That lets
the hand-worked examples build instances directly, and lets the validator check
a solution without relying on anything inside the optimization model.
"""
from dataclasses import dataclass, field
from pathlib import Path

from northstar.data import parameters, validate


@dataclass(frozen=True)
class LPOptions:
    """Model features. All off is Task 2 as written; config lp.base_options is the agreed base."""

    market_stock: bool = False  # ruling A7: markets may hold inventory
    overtime: bool = False  # ruling A11: capacity may be extended by paid overtime
    dock: bool = False  # deck slide 4: limit on daily inbound receipts
    trip_cost_share: bool = False  # add cost_per_trip / truck capacity to the per-case cost
    ending_stock: bool = False  # stock on the last day must reach each node's target
    late_delivery: bool = False  # Additional Task 1: demand may be met up to the grace period late


@dataclass(frozen=True)
class LateDelivery:
    """Parameters for late delivery (Additional Task 1). Index k = days late, 0 = on time."""

    grace: int  # most days late a unit may be delivered
    penalty: tuple  # CU per case delivered k days late
    churn: tuple  # probability a case delivered k days late costs its customer
    clv: dict  # (market, family) -> customer lifetime value, CU per affected case (synthetic)


@dataclass(frozen=True)
class Lane:
    origin: str
    dest: str
    lead_time: int  # days
    unit_cost: float  # CU per case used in the objective


@dataclass
class LPInstance:
    periods: list
    plants: list
    dcs: list
    markets: list
    families: list
    lanes: dict  # lane_id -> Lane
    hours_per_case: dict  # (plant, family) -> line hours per case
    unit_cost: dict  # (plant, family) -> CU per case
    line_hours: dict  # plant -> line hours per day
    holding_cost: dict  # (node, family) -> CU per case-day
    initial_inventory: dict  # (node, family) -> cases
    storage: dict  # node -> cases
    demand: dict  # (market, family, day) -> cases
    shortage_penalty: dict  # (market, family) -> CU per case
    fill_rate: dict  # market -> required fraction
    initial_pipeline: dict = field(default_factory=dict)  # (lane, family, arrival day) -> cases
    dock: dict = field(default_factory=dict)  # node -> cases per day
    overtime_cap: dict = field(default_factory=dict)  # plant -> hours per day
    overtime_cost: dict = field(default_factory=dict)  # plant -> CU per line hour
    ending_stock: dict = field(default_factory=dict)  # (node, family) -> minimum cases on the last day
    options: LPOptions = LPOptions()
    late: LateDelivery = None  # set when options.late_delivery is on

    @property
    def horizon(self):
        return max(self.periods)

    @property
    def stock_nodes(self):
        """Nodes that hold inventory. Markets only do so under the market_stock option."""
        extra = self.markets if self.options.market_stock else []
        return [*self.plants, *self.dcs, *extra]

    def inbound(self, node):
        return [a for a, lane in self.lanes.items() if lane.dest == node]

    def outbound(self, node):
        return [a for a, lane in self.lanes.items() if lane.origin == node]

    def can_ship(self, lane_id, day):
        """A shipment is allowed only if it arrives within the horizon.

        With late delivery (Additional Task 1, owner's choice), a shipment into a market may arrive up to
        `grace` days after the horizon, but only to serve demand due in the last days that is still
        outstanding (enforced in the model). Plant-to-DC shipments keep the horizon cut-off.
        """
        limit = self.horizon
        if self.options.late_delivery and self.late is not None and self.lanes[lane_id].dest in self.markets:
            limit += self.late.grace
        return day + self.lanes[lane_id].lead_time <= limit


def _nearest_dc_pipeline(config, tables, demand):
    """Provisional rule: day 1 demand is already in transit from each market's nearest DC."""
    assign = parameters.nearest_dc(tables["lanes"])
    pipeline = {}
    for market, dc in assign.items():
        for family in tables["products"]["product_id"]:
            pipeline[(f"{dc}-{market}", family, 1)] = demand[(market, family, 1)]
    return pipeline


def base_options(config):
    """The agreed base case, from config."""
    return LPOptions(**config["lp"]["base_options"])


def load_instance(root, config, options=None, tightness=None, initial_pipeline=None, preset=None):
    """Build the full 21-day instance from data/final.

    options: None uses the agreed base case.
    initial_pipeline: None uses config; otherwise "empty" or "day1_forecast_from_nearest_dc".
    preset: a folder name in data/sensitivity whose files replace the base files.
    """
    settings = config["lp"]
    options = base_options(config) if options is None else options
    tightness = settings["tightness_c"] if tightness is None else tightness
    final = Path(root) / config["paths"]["final_dir"]
    if preset:
        t = validate.load_preset(final, Path(root) / config["paths"]["sensitivity_dir"], preset)
    else:
        t = validate.load_tables(final)

    nodes = t["nodes"]
    by_type = {k: nodes.loc[nodes["node_type"] == k, "node_id"].tolist() for k in ("plant", "dc", "market")}
    families = t["products"]["product_id"].tolist()
    periods = t["calendar"].query("period == 'horizon'")["day"].astype(int).sort_values().tolist()

    capacity_per_truck = float(t["fleet"]["truck_capacity_cases"].iloc[0])
    lanes = {}
    for row in t["lanes"].itertuples():
        cost = row.cost_per_case + (row.cost_per_trip / capacity_per_truck if options.trip_cost_share else 0.0)
        lanes[row.lane_id] = Lane(row.origin_node_id, row.dest_node_id, int(row.lead_time_days), float(cost))

    production = t["production_params"].query("tightness_c == @tightness")
    if production.empty:
        raise ValueError(f"No production_params rows for tightness C = {tightness}")
    forecast = t["demand_scenarios"].query("scenario_id == scenario_id.min()")
    demand = {(r.node_id, r.product_id, int(r.day)): float(r.forecast_cases) for r in forecast.itertuples()}

    inventory = t["inventory_params"]
    labor = t["labor"].query("shift_id == 1").set_index("node_id")
    market = t["market_params"]

    pipeline_rule = settings["initial_pipeline"] if initial_pipeline is None else initial_pipeline
    if pipeline_rule == "empty":
        pipeline = {}
    elif pipeline_rule == "day1_forecast_from_nearest_dc":
        pipeline = _nearest_dc_pipeline(config, t, demand)
    else:
        raise ValueError(f"Unknown pipeline setting: {pipeline_rule}")

    return LPInstance(
        periods=periods,
        plants=by_type["plant"],
        dcs=by_type["dc"],
        markets=by_type["market"],
        families=families,
        lanes=lanes,
        hours_per_case={(r.node_id, r.product_id): float(r.hours_per_case) for r in production.itertuples()},
        unit_cost={(r.node_id, r.product_id): float(r.unit_production_cost) for r in production.itertuples()},
        line_hours={r.node_id: float(r.line_hours_per_day) for r in production.itertuples()},
        holding_cost={(r.node_id, r.product_id): float(r.holding_cost_per_case_day) for r in inventory.itertuples()},
        initial_inventory={(r.node_id, r.product_id): float(r.initial_inventory_cases) for r in inventory.itertuples()},
        storage=dict(zip(nodes["node_id"], nodes["storage_capacity_cases"].astype(float))),
        demand=demand,
        shortage_penalty={(r.node_id, r.product_id): float(r.shortage_penalty_per_case) for r in market.itertuples()},
        fill_rate={r.node_id: float(r.fill_rate_target) for r in market.itertuples()},
        initial_pipeline=pipeline,
        dock=dict(zip(nodes["node_id"], nodes["dock_capacity_cases_per_day"].astype(float))),
        overtime_cap={p: float(labor.loc[p, "overtime_cap_hours_per_day"]) for p in by_type["plant"]},
        overtime_cost={p: float(labor.loc[p, "overtime_rate"] * labor.loc[p, "crew_size"]) for p in by_type["plant"]},
        ending_stock={(r.node_id, r.product_id): float(r.safety_stock_cases) for r in inventory.itertuples()},
        options=options,
    )


def truncate(inst, days):
    """The same network with a shorter planning horizon (the 14-day case, H1-H3 in decisions.md).

    Keeps every physical parameter (line hours, docks, storage, opening stock, ending-stock targets) and the
    first `days` days of demand; the opening pipeline keeps only arrivals within the horizon. Ending-stock
    targets then apply at the new last day.
    """
    from dataclasses import replace

    if days >= inst.horizon:
        return inst
    periods = [t for t in inst.periods if t <= days]
    return replace(inst, periods=periods,
                   demand={k: v for k, v in inst.demand.items() if k[2] <= days},
                   initial_pipeline={k: v for k, v in inst.initial_pipeline.items() if k[2] <= days})


def with_late_delivery(inst, config, penalty_multiplier=1.0, churn_multiplier=1.0, clv_margin_multiple=None):
    """The same instance with late delivery switched on (Additional Task 1).

    CLV is synthetic (owner's choice): a multiple of the contribution margin per case, where margin =
    the market's real M5 price (the shortage penalty) minus the family's mean unit production cost.
    It is an aggregate expected-churn proxy, not customer-level data.
    """
    from dataclasses import replace

    cfg = config["late_delivery"]
    if not inst.options.market_stock:
        raise ValueError("Late delivery needs market stock (ruling A7): late cases are served from stock held at the market.")
    multiple = cfg["clv_margin_multiple"] if clv_margin_multiple is None else clv_margin_multiple
    mean_cost = {f: sum(inst.unit_cost[p, f] for p in inst.plants) / len(inst.plants) for f in inst.families}
    clv = {(m, f): multiple * (inst.shortage_penalty[m, f] - mean_cost[f]) for m in inst.markets for f in inst.families}
    late = LateDelivery(
        grace=int(cfg["grace_days"]),
        penalty=tuple(penalty_multiplier * float(v) for v in cfg["penalty_per_case"]),
        churn=tuple(min(1.0, churn_multiplier * float(v)) for v in cfg["churn_probability"]),
        clv=clv,
    )
    if len(late.penalty) != late.grace + 1 or len(late.churn) != late.grace + 1:
        raise ValueError("penalty_per_case and churn_probability need one value per delay, 0 to grace_days")
    return replace(inst, options=replace(inst.options, late_delivery=True), late=late)
