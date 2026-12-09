# Data dictionary

Generated from `src/northstar/data/schema.py` and the current CSV files. Do not edit by hand.

**Source classes:** REAL is taken directly from M5. DERIVED is calculated from M5 by a documented rule. PUBLISHED comes from a range or rule read in a paper (see `references.md`). ASSUMED is a provisional project assumption (see `assumptions.md`).

**Units:** cases are the scaled demand unit; CU is a synthetic cost unit, except for market prices, which are real M5 USD per case.

**Sensitivity presets:** `data/sensitivity/realistic_costs/` replaces `production_params`, `changeover` and `inventory_params`. `data/sensitivity/empirical_error_growth/` replaces `demand_scenarios`. Both use the same columns as the base files, and in the realistic preset `setup_theta` is the implied ratio.

## Table relationships

| Child table | Column | Parent table | Parent column |
|---|---|---|---|
| demand_history | node_id | nodes | node_id |
| demand_history | product_id | products | product_id |
| demand_history | day | calendar | day |
| demand_scenarios | node_id | nodes | node_id |
| demand_scenarios | product_id | products | product_id |
| demand_scenarios | day | calendar | day |
| lanes | origin_node_id | nodes | node_id |
| lanes | dest_node_id | nodes | node_id |
| production_params | node_id | nodes | node_id |
| production_params | product_id | products | product_id |
| changeover | node_id | nodes | node_id |
| changeover | from_product_id | products | product_id |
| changeover | to_product_id | products | product_id |
| inventory_params | node_id | nodes | node_id |
| inventory_params | product_id | products | product_id |
| labor | node_id | nodes | node_id |
| market_params | node_id | nodes | node_id |
| market_params | product_id | products | product_id |
| disruptions | scenario_id | demand_scenarios | scenario_id |
| disruptions | node_id | nodes | node_id |
| disruptions | start_day | calendar | day |
| disruptions | end_day | calendar | day |

## 1. nodes.csv

**Grain:** One row per plant, distribution centre or market. **Rows:** 9.  
**Primary key:** `node_id`.  
**Foreign keys:** none.  
**Relationships:** Parent of every node_id, including lane origins and destinations.

| Column | Type | Unit | Source | Description |
|---|---|---|---|---|
| `node_id` | str | id | ASSUMED | Node identifier |
| `node_type` | str | category | ASSUMED | plant, dc or market |
| `name` | str | text | ASSUMED | Node name |
| `city` | str | text | ASSUMED | Assumed US city |
| `state` | str | text | ASSUMED | US state of the assumed city |
| `latitude` | float | degrees | ASSUMED | City-centre latitude, rounded |
| `longitude` | float | degrees | ASSUMED | City-centre longitude, rounded |
| `storage_capacity_cases` | float | cases | ASSUMED | Storage limit S-bar_n |
| `dock_capacity_cases_per_day` | float | cases/day | ASSUMED | Dock limit B-bar_n |
| `m5_stores` | str | text | ASSUMED | M5 stores aggregated into a market, '-' otherwise |

Example rows:

| node_id | node_type | name | city | state | latitude | longitude | storage_capacity_cases | dock_capacity_cases_per_day | m5_stores |
|---|---|---|---|---|---|---|---|---|---|
| P1 | plant | Plant 1 | Salt Lake City | UT | 40.76 | -111.89 | 4462.0 | 2975.0 | - |
| P2 | plant | Plant 2 | St. Louis | MO | 38.63 | -90.2 | 4462.0 | 2975.0 | - |

## 2. products.csv

**Grain:** One row per product family. **Rows:** 2.  
**Primary key:** `product_id`.  
**Foreign keys:** none.  
**Relationships:** Parent of every product_id.

| Column | Type | Unit | Source | Description |
|---|---|---|---|---|
| `product_id` | str | id | ASSUMED | Product family identifier |
| `family_name` | str | text | ASSUMED | Family name |
| `m5_category` | str | category | REAL | Source M5 category |
| `m5_units_per_case` | int | units/case | ASSUMED | The single demand scaling constant |

Example rows:

| product_id | family_name | m5_category | m5_units_per_case |
|---|---|---|---|
| F1 | Food products | FOODS | 12 |
| F2 | Household products | HOUSEHOLD | 12 |

## 3. calendar.csv

**Grain:** One row per day: day <= 0 is history, day 1-21 is the planning horizon. **Rows:** 1,941.  
**Primary key:** `day`.  
**Foreign keys:** none.  
**Relationships:** Parent of every day column.

| Column | Type | Unit | Source | Description |
|---|---|---|---|---|
| `day` | int | day index | DERIVED | Project day; day = M5 index minus origin |
| `m5_d` | str | id | REAL | M5 day label such as d_1921 |
| `date` | date | YYYY-MM-DD | REAL | Calendar date |
| `weekday` | str | text | REAL | Weekday name |
| `dow` | int | 0=Monday | DERIVED | Day of week index |
| `wm_yr_wk` | int | id | REAL | Walmart week key, links to sell prices |
| `period` | str | category | ASSUMED | history or horizon |
| `event_name` | str | text | REAL | M5 event names, blank if none (may be blank) |
| `snap_CA` | int | 0/1 | REAL | SNAP purchase day, California |
| `snap_TX` | int | 0/1 | REAL | SNAP purchase day, Texas |
| `snap_WI` | int | 0/1 | REAL | SNAP purchase day, Wisconsin |

Example rows:

| day | m5_d | date | weekday | dow | wm_yr_wk | period | event_name | snap_CA | snap_TX | snap_WI |
|---|---|---|---|---|---|---|---|---|---|---|
| 20 | d_1940 | 2016-05-21 | Saturday | 5 | 11617 | horizon |  | 0 | 0 | 0 |
| 21 | d_1941 | 2016-05-22 | Sunday | 6 | 11617 | horizon |  | 0 | 0 | 0 |

## 4. demand_history.csv

**Grain:** One row per market, family and historical day. **Rows:** 19,410.  
**Primary key:** `node_id, product_id, day`.  
**Foreign keys:** `node_id` → `nodes.node_id`, `product_id` → `products.product_id`, `day` → `calendar.day`.  
**Relationships:** Source of forecasts and error calibration. Only split=train may be used for fitting.

| Column | Type | Unit | Source | Description |
|---|---|---|---|---|
| `node_id` | str | id | ASSUMED | Market |
| `product_id` | str | id | ASSUMED | Family |
| `day` | int | day index | DERIVED | Project day |
| `m5_units` | int | M5 units | REAL | Aggregated M5 unit sales |
| `demand_cases` | float | cases | DERIVED | m5_units / m5_units_per_case |
| `split` | str | category | ASSUMED | train (day <= 0), or holdout (day 1-21, never used for fitting) |
| `is_closure` | int | 0/1 | DERIVED | 1 if units are below the closure threshold of the series median |

Example rows:

| node_id | product_id | day | m5_units | demand_cases | split | is_closure |
|---|---|---|---|---|---|---|
| M1 | F1 | -1919 | 5432 | 452.666667 | train | 0 |
| M1 | F1 | -1918 | 5058 | 421.5 | train | 0 |

## 5. demand_scenarios.csv

**Grain:** One row per scenario, market, family and horizon day. **Rows:** 6,300.  
**Primary key:** `scenario_id, node_id, product_id, day`.  
**Foreign keys:** `node_id` → `nodes.node_id`, `product_id` → `products.product_id`, `day` → `calendar.day`.  
**Relationships:** Built from demand_history train rows. Parent of disruptions.scenario_id.

| Column | Type | Unit | Source | Description |
|---|---|---|---|---|
| `scenario_id` | int | id | ASSUMED | Scenario |
| `node_id` | str | id | ASSUMED | Market |
| `product_id` | str | id | ASSUMED | Family |
| `day` | int | day index | DERIVED | Horizon day 1-21 |
| `forecast_cases` | float | cases | DERIVED | Point forecast (level x day-of-week x SNAP uplift) from train data, equal across scenarios |
| `error_sigma_log` | float | log scale | DERIVED | Standard deviation of the log forecast error at this horizon |
| `demand_cases` | float | cases | ASSUMED | Scenario demand |
| `probability` | float | probability | ASSUMED | p_s, repeated on each row of the scenario |

Example rows:

| scenario_id | node_id | product_id | day | forecast_cases | error_sigma_log | demand_cases | probability |
|---|---|---|---|---|---|---|---|
| 1 | M1 | F1 | 1 | 478.7904 | 0.089541 | 454.9916 | 0.0333333333333333 |
| 1 | M1 | F1 | 2 | 434.1385 | 0.090792 | 401.1779 | 0.0333333333333333 |

## 6. lanes.csv

**Grain:** One row per directed transport lane. **Rows:** 14.  
**Primary key:** `lane_id`.  
**Foreign keys:** `origin_node_id` → `nodes.node_id`, `dest_node_id` → `nodes.node_id`.  
**Relationships:** Defines in(n) and out(n) in the inventory balance.

| Column | Type | Unit | Source | Description |
|---|---|---|---|---|
| `lane_id` | str | id | ASSUMED | Lane such as P1-D2 |
| `origin_node_id` | str | id | ASSUMED | Origin |
| `dest_node_id` | str | id | ASSUMED | Destination |
| `lane_type` | str | category | ASSUMED | plant_dc or dc_market |
| `great_circle_miles` | float | miles | DERIVED | Great-circle distance between assumed cities |
| `road_miles` | float | miles | ASSUMED | Great-circle miles times circuity factor |
| `lead_time_days` | int | days | ASSUMED | L_a, 1 or 2 |
| `cost_per_case` | float | CU/case | ASSUMED | c^u_a |
| `cost_per_trip` | float | CU/trip | ASSUMED | c^trip_a |

Example rows:

| lane_id | origin_node_id | dest_node_id | lane_type | great_circle_miles | road_miles | lead_time_days | cost_per_case | cost_per_trip |
|---|---|---|---|---|---|---|---|---|
| P1-D1 | P1 | D1 | plant_dc | 505.17 | 606.21 | 1 | 0.25 | 1665.52 |
| P1-D2 | P1 | D2 | plant_dc | 922.75 | 1107.31 | 2 | 0.25 | 2918.26 |

## 7. production_params.csv

**Grain:** One row per plant, family and capacity-tightness case. **Rows:** 12.  
**Primary key:** `node_id, product_id, tightness_c`.  
**Foreign keys:** `node_id` → `nodes.node_id`, `product_id` → `products.product_id`.  
**Relationships:** Select one tightness_c per run. Capacity uses both families at the plant.

| Column | Type | Unit | Source | Description |
|---|---|---|---|---|
| `node_id` | str | id | ASSUMED | Plant |
| `product_id` | str | id | ASSUMED | Family |
| `tightness_c` | float | ratio | PUBLISHED | Capacity factor C |
| `hours_per_case` | float | line hours/case | ASSUMED | a_pf |
| `cases_per_hour` | float | cases/line hour | ASSUMED | Production rate, 1 / a_pf |
| `labor_hours_per_case` | float | worker hours/case | ASSUMED | a_pf times crew size |
| `unit_production_cost` | float | CU/case | PUBLISHED | c_pf, in the published range, with plants within the allowed gap per family |
| `setup_theta` | float | ratio | PUBLISHED | Setup-to-production cost ratio |
| `setup_cost` | float | CU/setup | PUBLISHED | theta times c_pf, for Layer 4a |
| `line_hours_per_day` | float | line hours/day | DERIVED | H_pt = C times mean daily demand-hours at the plant |
| `initial_setup` | int | 0/1 | ASSUMED | 1 if the line starts day 1 set up for this family |

Example rows:

| node_id | product_id | tightness_c | hours_per_case | cases_per_hour | labor_hours_per_case | unit_production_cost | setup_theta | setup_cost | line_hours_per_day | initial_setup |
|---|---|---|---|---|---|---|---|---|---|---|
| P1 | F1 | 1.5 | 0.00548272 | 182.3912 | 0.065793 | 5.6299 | 1000 | 5629.9 | 13.0612 | 1 |
| P1 | F2 | 1.5 | 0.0068534 | 145.9129 | 0.082241 | 1.6297 | 1000 | 1629.7 | 13.0612 | 0 |

## 8. changeover.csv

**Grain:** One row per plant and ordered pair of different families. **Rows:** 4.  
**Primary key:** `node_id, from_product_id, to_product_id`.  
**Foreign keys:** `node_id` → `nodes.node_id`, `from_product_id` → `products.product_id`, `to_product_id` → `products.product_id`.  
**Relationships:** Cost is scaled from production_params.setup_cost of the destination family.

| Column | Type | Unit | Source | Description |
|---|---|---|---|---|
| `node_id` | str | id | ASSUMED | Plant |
| `from_product_id` | str | id | ASSUMED | Family before the changeover |
| `to_product_id` | str | id | ASSUMED | Family after the changeover |
| `changeover_hours` | float | line hours | ASSUMED | Delta_pfg |
| `changeover_cost` | float | CU/changeover | ASSUMED | c^chg_pfg |

Example rows:

| node_id | from_product_id | to_product_id | changeover_hours | changeover_cost |
|---|---|---|---|---|
| P1 | F1 | F2 | 1.5 | 312.51 |
| P1 | F2 | F1 | 3.0 | 418.16 |

## 9. inventory_params.csv

**Grain:** One row per node and family. **Rows:** 18.  
**Primary key:** `node_id, product_id`.  
**Foreign keys:** `node_id` → `nodes.node_id`, `product_id` → `products.product_id`.  
**Relationships:** Market rows are used: markets may hold stock (ruling A7) and must end the horizon with stock.

| Column | Type | Unit | Source | Description |
|---|---|---|---|---|
| `node_id` | str | id | ASSUMED | Node |
| `product_id` | str | id | ASSUMED | Family |
| `holding_cost_per_case_day` | float | CU/case-day | PUBLISHED | h_nf, drawn from the published range |
| `initial_inventory_cases` | float | cases | ASSUMED | I_nf0; markets open with their day 1 forecast |
| `safety_stock_cases` | float | cases | ASSUMED | Minimum stock at the end of the horizon, to prepare for day 22 |

Example rows:

| node_id | product_id | holding_cost_per_case_day | initial_inventory_cases | safety_stock_cases |
|---|---|---|---|---|
| P1 | F1 | 3.8407 | 1083.68 | 0.0 |
| P1 | F2 | 1.5001 | 403.59 | 0.0 |

## 10. labor.csv

**Grain:** One row per plant and shift. **Rows:** 6.  
**Primary key:** `node_id, shift_id`.  
**Foreign keys:** `node_id` → `nodes.node_id`.  
**Relationships:** Used by the Layer 5 workforce block.

| Column | Type | Unit | Source | Description |
|---|---|---|---|---|
| `node_id` | str | id | ASSUMED | Plant |
| `shift_id` | int | id | ASSUMED | Shift index k |
| `shift_hours` | float | hours | ASSUMED | G |
| `crew_size` | int | workers | ASSUMED | rho, minimum crew for an open shift |
| `max_workers` | int | workers | ASSUMED | W^max_pk |
| `regular_rate` | float | CU/worker-hour | ASSUMED | r^reg |
| `overtime_rate` | float | CU/worker-hour | ASSUMED | r^ot |
| `overtime_cap_hours_per_day` | float | hours/day | ASSUMED | O-bar, plant-level |
| `available_mask` | str | Mon..Sun 0/1 | ASSUMED | Shift availability by weekday |

Example rows:

| node_id | shift_id | shift_hours | crew_size | max_workers | regular_rate | overtime_rate | overtime_cap_hours_per_day | available_mask |
|---|---|---|---|---|---|---|---|---|
| P1 | 1 | 8.0 | 12 | 16 | 25.0 | 37.5 | 4.0 | 1111111 |
| P1 | 2 | 8.0 | 12 | 16 | 25.0 | 37.5 | 4.0 | 1111111 |

## 11. fleet.csv

**Grain:** One row per truck pool. **Rows:** 1.  
**Primary key:** `fleet_id`.  
**Foreign keys:** none.  
**Relationships:** Single pool shared by all lanes, as in the deck's fleet constraint.

| Column | Type | Unit | Source | Description |
|---|---|---|---|---|
| `fleet_id` | str | id | ASSUMED | Truck pool |
| `truck_capacity_cases` | float | cases/truck | ASSUMED | kappa |
| `fleet_size_trucks` | int | trucks | DERIVED | N-bar, available every day |
| `max_extra_trucks_per_day` | int | trucks/day | ASSUMED | e-bar |
| `premium_cost_per_truck_day` | float | CU/truck-day | ASSUMED | Deck's theta for premium trucks |

Example rows:

| fleet_id | truck_capacity_cases | fleet_size_trucks | max_extra_trucks_per_day | premium_cost_per_truck_day |
|---|---|---|---|---|
| FLEET1 | 1000 | 18 | 3 | 600.0 |

## 12. market_params.csv

**Grain:** One row per market and family. **Rows:** 10.  
**Primary key:** `node_id, product_id`.  
**Foreign keys:** `node_id` → `nodes.node_id`, `product_id` → `products.product_id`.  
**Relationships:** The deck's fill rate is per market, so fill_rate_target must be equal across a market's rows.

| Column | Type | Unit | Source | Description |
|---|---|---|---|---|
| `node_id` | str | id | ASSUMED | Market |
| `product_id` | str | id | ASSUMED | Family |
| `avg_price_per_case` | float | USD/case | DERIVED | Sales-weighted M5 price over the last 364 train days, times units per case |
| `fill_rate_target` | float | fraction | ASSUMED | beta |
| `shortage_penalty_per_case` | float | CU/case | ASSUMED | pi_mf = multiple of price per case |

Example rows:

| node_id | product_id | avg_price_per_case | fill_rate_target | shortage_penalty_per_case |
|---|---|---|---|---|
| M1 | F1 | 31.9633 | 0.95 | 31.9633 |
| M1 | F2 | 50.6637 | 0.95 | 50.6637 |

## 13. disruptions.csv

**Grain:** One row per plant outage; scenarios without a row have no outage. **Rows:** 6.  
**Primary key:** `disruption_id`.  
**Foreign keys:** `scenario_id` → `demand_scenarios.scenario_id`, `node_id` → `nodes.node_id`, `start_day` → `calendar.day`, `end_day` → `calendar.day`.  
**Relationships:** Overlay on demand_scenarios through scenario_id.

| Column | Type | Unit | Source | Description |
|---|---|---|---|---|
| `disruption_id` | str | id | ASSUMED | Outage identifier |
| `scenario_id` | int | id | ASSUMED | Scenario containing this outage |
| `node_id` | str | id | ASSUMED | Plant affected |
| `start_day` | int | day index | ASSUMED | First outage day |
| `duration_days` | int | days | ASSUMED | Length, 2 to 4 |
| `end_day` | int | day index | ASSUMED | Last outage day |
| `capacity_fraction` | float | fraction | ASSUMED | Share of plant hours available during the outage |
| `probability` | float | probability | ASSUMED | Equal to the scenario probability |

Example rows:

| disruption_id | scenario_id | node_id | start_day | duration_days | end_day | capacity_fraction | probability |
|---|---|---|---|---|---|---|---|
| OUT01 | 5 | P1 | 13 | 2 | 14 | 0.0 | 0.0333333333333333 |
| OUT02 | 10 | P2 | 1 | 3 | 3 | 0.0 | 0.0333333333333333 |
