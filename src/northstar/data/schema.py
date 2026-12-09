"""Single definition of the 13 CSV tables.

The validator and the generated data dictionary both read this module, so the
documentation cannot drift away from what is checked.

Source classes:
    REAL       taken directly from the M5 files
    DERIVED    calculated from M5 by a documented rule
    PUBLISHED  range or rule read in a published paper (see docs/references.md)
    ASSUMED    project assumption, provisional until approved
"""
from dataclasses import dataclass, field

REAL, DERIVED, PUBLISHED, ASSUMED = "REAL", "DERIVED", "PUBLISHED", "ASSUMED"


@dataclass(frozen=True)
class Column:
    name: str
    dtype: str  # str, int, float, date
    unit: str
    description: str
    source: str
    nonneg: bool = False
    nullable: bool = False


@dataclass(frozen=True)
class Table:
    name: str
    grain: str
    columns: tuple
    primary_key: tuple
    foreign_keys: tuple = field(default_factory=tuple)  # (columns, parent table, parent column)
    relationships: str = ""

    @property
    def filename(self):
        return f"{self.name}.csv"

    @property
    def column_names(self):
        return [c.name for c in self.columns]


C = Column

TABLES = (
    Table(
        "nodes",
        "One row per plant, distribution centre or market",
        (
            C("node_id", "str", "id", "Node identifier", ASSUMED),
            C("node_type", "str", "category", "plant, dc or market", ASSUMED),
            C("name", "str", "text", "Node name", ASSUMED),
            C("city", "str", "text", "Assumed US city", ASSUMED),
            C("state", "str", "text", "US state of the assumed city", ASSUMED),
            C("latitude", "float", "degrees", "City-centre latitude, rounded", ASSUMED),
            C("longitude", "float", "degrees", "City-centre longitude, rounded", ASSUMED),
            C("storage_capacity_cases", "float", "cases", "Storage limit S-bar_n", ASSUMED, nonneg=True),
            C("dock_capacity_cases_per_day", "float", "cases/day", "Dock limit B-bar_n", ASSUMED, nonneg=True),
            C("m5_stores", "str", "text", "M5 stores aggregated into a market, '-' otherwise", ASSUMED),
        ),
        ("node_id",),
        relationships="Parent of every node_id, including lane origins and destinations.",
    ),
    Table(
        "products",
        "One row per product family",
        (
            C("product_id", "str", "id", "Product family identifier", ASSUMED),
            C("family_name", "str", "text", "Family name", ASSUMED),
            C("m5_category", "str", "category", "Source M5 category", REAL),
            C("m5_units_per_case", "int", "units/case", "The single demand scaling constant", ASSUMED, nonneg=True),
        ),
        ("product_id",),
        relationships="Parent of every product_id.",
    ),
    Table(
        "calendar",
        "One row per day: day <= 0 is history, day 1-21 is the planning horizon",
        (
            C("day", "int", "day index", "Project day; day = M5 index minus origin", DERIVED),
            C("m5_d", "str", "id", "M5 day label such as d_1921", REAL),
            C("date", "date", "YYYY-MM-DD", "Calendar date", REAL),
            C("weekday", "str", "text", "Weekday name", REAL),
            C("dow", "int", "0=Monday", "Day of week index", DERIVED, nonneg=True),
            C("wm_yr_wk", "int", "id", "Walmart week key, links to sell prices", REAL),
            C("period", "str", "category", "history or horizon", ASSUMED),
            C("event_name", "str", "text", "M5 event names, blank if none", REAL, nullable=True),
            C("snap_CA", "int", "0/1", "SNAP purchase day, California", REAL, nonneg=True),
            C("snap_TX", "int", "0/1", "SNAP purchase day, Texas", REAL, nonneg=True),
            C("snap_WI", "int", "0/1", "SNAP purchase day, Wisconsin", REAL, nonneg=True),
        ),
        ("day",),
        relationships="Parent of every day column.",
    ),
    Table(
        "demand_history",
        "One row per market, family and historical day",
        (
            C("node_id", "str", "id", "Market", ASSUMED),
            C("product_id", "str", "id", "Family", ASSUMED),
            C("day", "int", "day index", "Project day", DERIVED),
            C("m5_units", "int", "M5 units", "Aggregated M5 unit sales", REAL, nonneg=True),
            C("demand_cases", "float", "cases", "m5_units / m5_units_per_case", DERIVED, nonneg=True),
            C("split", "str", "category", "train (day <= 0), or holdout (day 1-21, never used for fitting)", ASSUMED),
            C("is_closure", "int", "0/1", "1 if units are below the closure threshold of the series median", DERIVED, nonneg=True),
        ),
        ("node_id", "product_id", "day"),
        (("node_id", "nodes", "node_id"), ("product_id", "products", "product_id"), ("day", "calendar", "day")),
        "Source of forecasts and error calibration. Only split=train may be used for fitting.",
    ),
    Table(
        "demand_scenarios",
        "One row per scenario, market, family and horizon day",
        (
            C("scenario_id", "int", "id", "Scenario", ASSUMED),
            C("node_id", "str", "id", "Market", ASSUMED),
            C("product_id", "str", "id", "Family", ASSUMED),
            C("day", "int", "day index", "Horizon day 1-21", DERIVED),
            C("forecast_cases", "float", "cases", "Point forecast (level x day-of-week x SNAP uplift) from train data, equal across scenarios", DERIVED, nonneg=True),
            C("error_sigma_log", "float", "log scale", "Standard deviation of the log forecast error at this horizon", DERIVED, nonneg=True),
            C("demand_cases", "float", "cases", "Scenario demand", ASSUMED, nonneg=True),
            C("probability", "float", "probability", "p_s, repeated on each row of the scenario", ASSUMED, nonneg=True),
        ),
        ("scenario_id", "node_id", "product_id", "day"),
        (("node_id", "nodes", "node_id"), ("product_id", "products", "product_id"), ("day", "calendar", "day")),
        "Built from demand_history train rows. Parent of disruptions.scenario_id.",
    ),
    Table(
        "lanes",
        "One row per directed transport lane",
        (
            C("lane_id", "str", "id", "Lane such as P1-D2", ASSUMED),
            C("origin_node_id", "str", "id", "Origin", ASSUMED),
            C("dest_node_id", "str", "id", "Destination", ASSUMED),
            C("lane_type", "str", "category", "plant_dc or dc_market", ASSUMED),
            C("great_circle_miles", "float", "miles", "Great-circle distance between assumed cities", DERIVED, nonneg=True),
            C("road_miles", "float", "miles", "Great-circle miles times circuity factor", ASSUMED, nonneg=True),
            C("lead_time_days", "int", "days", "L_a, 1 or 2", ASSUMED, nonneg=True),
            C("cost_per_case", "float", "CU/case", "c^u_a", ASSUMED, nonneg=True),
            C("cost_per_trip", "float", "CU/trip", "c^trip_a", ASSUMED, nonneg=True),
        ),
        ("lane_id",),
        (("origin_node_id", "nodes", "node_id"), ("dest_node_id", "nodes", "node_id")),
        "Defines in(n) and out(n) in the inventory balance.",
    ),
    Table(
        "production_params",
        "One row per plant, family and capacity-tightness case",
        (
            C("node_id", "str", "id", "Plant", ASSUMED),
            C("product_id", "str", "id", "Family", ASSUMED),
            C("tightness_c", "float", "ratio", "Capacity factor C", PUBLISHED, nonneg=True),
            C("hours_per_case", "float", "line hours/case", "a_pf", ASSUMED, nonneg=True),
            C("cases_per_hour", "float", "cases/line hour", "Production rate, 1 / a_pf", ASSUMED, nonneg=True),
            C("labor_hours_per_case", "float", "worker hours/case", "a_pf times crew size", ASSUMED, nonneg=True),
            C("unit_production_cost", "float", "CU/case", "c_pf, in the published range, with plants within the allowed gap per family", PUBLISHED, nonneg=True),
            C("setup_theta", "float", "ratio", "Setup-to-production cost ratio", PUBLISHED, nonneg=True),
            C("setup_cost", "float", "CU/setup", "theta times c_pf, for Layer 4a", PUBLISHED, nonneg=True),
            C("line_hours_per_day", "float", "line hours/day", "H_pt = C times mean daily demand-hours at the plant", DERIVED, nonneg=True),
            C("initial_setup", "int", "0/1", "1 if the line starts day 1 set up for this family", ASSUMED, nonneg=True),
        ),
        ("node_id", "product_id", "tightness_c"),
        (("node_id", "nodes", "node_id"), ("product_id", "products", "product_id")),
        "Select one tightness_c per run. Capacity uses both families at the plant.",
    ),
    Table(
        "changeover",
        "One row per plant and ordered pair of different families",
        (
            C("node_id", "str", "id", "Plant", ASSUMED),
            C("from_product_id", "str", "id", "Family before the changeover", ASSUMED),
            C("to_product_id", "str", "id", "Family after the changeover", ASSUMED),
            C("changeover_hours", "float", "line hours", "Delta_pfg", ASSUMED, nonneg=True),
            C("changeover_cost", "float", "CU/changeover", "c^chg_pfg", ASSUMED, nonneg=True),
        ),
        ("node_id", "from_product_id", "to_product_id"),
        (("node_id", "nodes", "node_id"), ("from_product_id", "products", "product_id"), ("to_product_id", "products", "product_id")),
        "Cost is scaled from production_params.setup_cost of the destination family.",
    ),
    Table(
        "inventory_params",
        "One row per node and family",
        (
            C("node_id", "str", "id", "Node", ASSUMED),
            C("product_id", "str", "id", "Family", ASSUMED),
            C("holding_cost_per_case_day", "float", "CU/case-day", "h_nf, drawn from the published range", PUBLISHED, nonneg=True),
            C("initial_inventory_cases", "float", "cases", "I_nf0; markets open with their day 1 forecast", ASSUMED, nonneg=True),
            C("safety_stock_cases", "float", "cases", "Minimum stock at the end of the horizon, to prepare for day 22", ASSUMED, nonneg=True),
        ),
        ("node_id", "product_id"),
        (("node_id", "nodes", "node_id"), ("product_id", "products", "product_id")),
        "Market rows are used: markets may hold stock (ruling A7) and must end the horizon with stock.",
    ),
    Table(
        "labor",
        "One row per plant and shift",
        (
            C("node_id", "str", "id", "Plant", ASSUMED),
            C("shift_id", "int", "id", "Shift index k", ASSUMED, nonneg=True),
            C("shift_hours", "float", "hours", "G", ASSUMED, nonneg=True),
            C("crew_size", "int", "workers", "rho, minimum crew for an open shift", ASSUMED, nonneg=True),
            C("max_workers", "int", "workers", "W^max_pk", ASSUMED, nonneg=True),
            C("regular_rate", "float", "CU/worker-hour", "r^reg", ASSUMED, nonneg=True),
            C("overtime_rate", "float", "CU/worker-hour", "r^ot", ASSUMED, nonneg=True),
            C("overtime_cap_hours_per_day", "float", "hours/day", "O-bar, plant-level", ASSUMED, nonneg=True),
            C("available_mask", "str", "Mon..Sun 0/1", "Shift availability by weekday", ASSUMED),
        ),
        ("node_id", "shift_id"),
        (("node_id", "nodes", "node_id"),),
        "Used by the Layer 5 workforce block.",
    ),
    Table(
        "fleet",
        "One row per truck pool",
        (
            C("fleet_id", "str", "id", "Truck pool", ASSUMED),
            C("truck_capacity_cases", "float", "cases/truck", "kappa", ASSUMED, nonneg=True),
            C("fleet_size_trucks", "int", "trucks", "N-bar, available every day", DERIVED, nonneg=True),
            C("max_extra_trucks_per_day", "int", "trucks/day", "e-bar", ASSUMED, nonneg=True),
            C("premium_cost_per_truck_day", "float", "CU/truck-day", "Deck's theta for premium trucks", ASSUMED, nonneg=True),
        ),
        ("fleet_id",),
        relationships="Single pool shared by all lanes, as in the deck's fleet constraint.",
    ),
    Table(
        "market_params",
        "One row per market and family",
        (
            C("node_id", "str", "id", "Market", ASSUMED),
            C("product_id", "str", "id", "Family", ASSUMED),
            C("avg_price_per_case", "float", "USD/case", "Sales-weighted M5 price over the last 364 train days, times units per case", DERIVED, nonneg=True),
            C("fill_rate_target", "float", "fraction", "beta", ASSUMED, nonneg=True),
            C("shortage_penalty_per_case", "float", "CU/case", "pi_mf = multiple of price per case", ASSUMED, nonneg=True),
        ),
        ("node_id", "product_id"),
        (("node_id", "nodes", "node_id"), ("product_id", "products", "product_id")),
        "The deck's fill rate is per market, so fill_rate_target must be equal across a market's rows.",
    ),
    Table(
        "disruptions",
        "One row per plant outage; scenarios without a row have no outage",
        (
            C("disruption_id", "str", "id", "Outage identifier", ASSUMED),
            C("scenario_id", "int", "id", "Scenario containing this outage", ASSUMED),
            C("node_id", "str", "id", "Plant affected", ASSUMED),
            C("start_day", "int", "day index", "First outage day", ASSUMED),
            C("duration_days", "int", "days", "Length, 2 to 4", ASSUMED, nonneg=True),
            C("end_day", "int", "day index", "Last outage day", ASSUMED),
            C("capacity_fraction", "float", "fraction", "Share of plant hours available during the outage", ASSUMED, nonneg=True),
            C("probability", "float", "probability", "Equal to the scenario probability", ASSUMED, nonneg=True),
        ),
        ("disruption_id",),
        (("scenario_id", "demand_scenarios", "scenario_id"), ("node_id", "nodes", "node_id"), ("start_day", "calendar", "day"), ("end_day", "calendar", "day")),
        "Overlay on demand_scenarios through scenario_id.",
    ),
)

BY_NAME = {t.name: t for t in TABLES}
