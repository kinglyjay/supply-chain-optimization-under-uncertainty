# Assumption register

Every assumption in the project, why it was chosen, and how it was validated. Generated from `config/assumption_register.json`, which also feeds the Excel workbook, so edit that file and run `run_excel.py`.

**Validation means different things here, so each row has an evidence level. Most assumptions can't be validated against real-world data, because NorthStar is fictional.** A passing check at level D shows a value is applied correctly, not that it's realistic.

| Level | Meaning | Assumptions |
|---|---|---:|
| A | Checked against real M5 data | 11 |
| B | Read in a published source | 5 |
| C | Compared with an outside benchmark, often secondary coverage | 5 |
| D | Internal consistency checks only: shows the value is applied correctly, not that it is realistic | 56 |
| E | Judgement, not validated. No evidence supports the value | 29 |

**Total: 106 assumptions.** Values can be changed in `config/data_config.json`, then re-run the pipeline.

## Fixed by the project brief

| ID | Assumption | Source and status | Why | Validation | Level | Effect |
|---|---|---|---|---|---|---|
| B1 | Network of 2 plants, 2 DCs, 5 markets | Brief; **Fixed** | Stated in the deck, the 15-week plan and Task 1. | Automated check confirms the node counts in nodes.csv. | D | Scope, not tested. |
| B2 | 2 product families | Brief; **Fixed** | Stated in the plan and Task 1. | Automated check confirms 2 rows in products.csv. | D | Scope, not tested. With 3 or more, changeover cycles (A5) would need revisiting. |
| B3 | 21 daily periods | Brief; **Fixed** | Stated in the deck, plan and Task 1. | Automated checks confirm days 1-21 are present and calendar dates are consecutive. | A | Scope, not tested. |
| B4 | Lead times of 1 to 2 days | Brief; **Fixed** | Stated in the deck, plan and Task 1. | Automated check confirms every lane is 1 or 2 days. Generator stops if a lane would need more. | D | See N4 for how lanes are assigned. |
| B5 | Outages last 2 to 4 days | Brief; **Fixed** | Stated in the deck and plan. | Automated check confirms every outage length. | D | Used from Layer 6. |
| B6 | 30 scenarios, with 20 as the first fallback | Brief; **Fixed** | Within the deck's 20-30, and your fallback order. | Automated test confirms the first 20 scenarios stay identical if the count falls to 20. | D | Used from Layer 6. |

## Demand

| ID | Assumption | Source and status | Why | Validation | Level | Effect |
|---|---|---|---|---|---|---|
| D1 | F1 = M5 FOODS, F2 = M5 HOUSEHOLD; HOBBIES excluded | Assumed; **Provisional** | Two families are needed, and these two fit a consumer goods company. | M5 totals show the two kept categories are 90.7% of unit sales (FOODS 68.6%, HOUSEHOLD 22.1%), so little demand is dropped. | A | Not tested. |
| D2 | Store mapping: M1 = CA_1+CA_2, M2 = CA_3+CA_4, M3 = TX_1+TX_2, M4 = TX_3, M5 = WI_1+WI_2+WI_3 | Assumed; **Approved** | Keeps stores in their real state and gives 5 markets from 10 stores. | Automated checks confirm each store maps once and each market's totals match the raw M5 file. M5 does not publish store cities, so which store sits in which city cannot be validated. | D | Not tested. |
| D3 | 12 M5 units per case, as one constant | Assumed; **Approved** | Gives about 3,000 cases a day, so truck counts stay small integers. | Automated check confirms demand = units / 12 everywhere, so market and family shares stay real. M5 has no case sizes, so 12 itself cannot be validated. | D | Scales volumes. Not tested. |
| D4 | Planning window is the last 21 M5 days, 2-22 May 2016 | Assumed; **Provisional** | Keeps three full Monday-to-Sunday weeks of real demand unseen for out-of-sample testing. | Calendar checks confirm the dates. M5 shows no closure days in this window. | A | A different window would change every demand figure. Not tested. |
| D5 | Only the 1,920 earlier days are used for fitting | Assumed; **Provisional** | Stops holdout demand leaking into forecasts or parameters. | Automated test multiplies holdout demand by 50 and confirms forecasts, SNAP uplifts and calibration do not change. | A | Protects the out-of-sample test. |
| D6 | Days below 10% of a series' median are closures, excluded from fitting | Assumed; **Provisional** | Stores close at Christmas, which would distort averages. | In M5 this rule flags 25 December only (50 market-family rows), with near-zero sales. | A | Small. |
| D7 | Forecast = 28-day non-SNAP level x 364-day day-of-week index x SNAP uplift | Derived; **Approved** | Simple and explainable. SNAP was added at your request, and its dates are published in advance. | Backtested over 104 origins on training data. On the unused holdout it is 5.3% low for Food and 2.5% low for Household. A trend term failed a pass rule fixed in advance. The report should state this bias. | A | Forecast bias flows into all costs. |
| D8 | Lognormal error with variance a + b*h, corrected so expected demand equals the forecast | Assumed; **Provisional** | Keeps demand positive and gives error that grows with horizon, as the deck requires. | Automated check confirms scenario means match forecasts. Holdout coverage: 97.1% (Food) and 95.2% (Household) of market-days fall inside the scenario range. Lognormality itself was not tested. | D | Used from Layer 6. |
| D9 | Average error level matches the backtest | Derived; **Provisional** | Uses real forecast performance. | Measured from 104 weekly backtest origins. Origins overlap, so they are not independent samples. | A | Used from Layer 6. |
| D10 | Error growth: sigma(21)/sigma(1) = 1.25, as the base case | Assumed; **Approved** | IMPOSED MODELLING ASSUMPTION to meet the brief's growth requirement. | Not supported by M5 at this size: real fits are 1.087 (Food) and 1.091 (Household). Those fits are kept as a sensitivity preset. Must not be reported as an M5 finding. | E | Used from Layer 6, with the preset to test it. |
| D11 | Cross-market error correlation: 0.56 (Food), 0.60 (Household) | Derived; **Provisional** | Markets share common demand swings. | Measured from late-horizon backtest errors. Applied to the persistent part of the error only. | A | Used from Layer 6. |
| D12 | Equal scenario probabilities of 1/30 | Assumed; **Provisional** | Standard for sampled scenarios. | Automated check confirms probabilities sum to 1. | D | Used from Layer 6. |

## Production and capacity

| ID | Assumption | Source and status | Why | Validation | Level | Effect |
|---|---|---|---|---|---|---|
| R1 | Unit cost in [1, 10] CU per case, with plants within 10% per family | Published range, constrained; **Approved** | Published range, with your constraint so plants don't specialize by chance. | Range read in Gruson et al., working paper p. 18. Automated checks confirm the range and the gap. Departs from the paper: costs don't vary over time, because the deck's c_pf has no time index, and plant costs are linked. | B | Production is 51% of base cost. |
| R2 | Holding cost in [1, 5] CU per case-day | Published range; **Approved** | Published range, kept as the baseline at your request. | Read in Gruson et al., p. 18. Automated check confirms the range. At this scale it is 3-16% of price per day, which is unrealistic; the published range is abstract. | B | Tested: the realistic preset lowers holding from 33,334 to 526 CU. |
| R3 | Setup cost = theta x unit cost, base theta = 1000 | Published rule, chosen value; **Approved** | Published rule and values. You approved the base value. | Read in Gruson et al., p. 18. Automated check confirms the formula. Used by Layer 4a. | B | Sets 4a's setup cost: 113,806 CU in the base plan, whose +32.3% over the LP mostly reflects 4a having no carry-over. |
| R4 | Capacity H = C x mean daily demand-hours, with C = 1.5, 1.75, 2.0 | Published rule; **Approved** | Credited to Gruson et al. (2018), Eq. (35), by your decision. | Read in the working paper, p. 35. Extended from units to line hours, using training demand. Effective C on the forecast is 1.38, 1.61 and 1.84. Compare the equation number with the Omega version before submission. | B | Tested: C = 1.5 adds 0.6% to cost; C = 2.0 lowers it 0.1%. |
| R5 | Each plant sized for 50% of demand | Assumed; **Provisional** | Neutral starting point. The optimizer can allocate differently. | Sizing only. The solved plan uses P1 at 44% and P2 at 60% of line hours, so it isn't forced to be equal. | D | Not tested. |
| R6 | Line speed factors: plants 1.0 and 1.1; families 1.0 and 1.25 | Assumed; **Provisional** | Gives plants and families real differences. | Automated check confirms rates and hours agree. No outside evidence. | E | Not tested. |
| R7 | Plants average 16 line hours at C = 1.75 | Assumed; **Provisional** | Equals two 8-hour shifts in the base case. | Automated check confirms line hours fit within available shifts in every case. | D | Sets the scale of a_pf. |
| R8 | Changeover time: F1 to F2 1.5 h, F2 to F1 3.0 h; P2 takes 10% longer | Assumed; **Provisional** | Reasoning: moving to food needs more cleaning. | Automated check confirms both directions exist. No outside evidence. Used by Layer 4b. | E | Little effect alone: with zero cost but full time, 39 changeovers add only 2,200 CU above the LP. |
| R9 | Changeover cost = 10 case prices of the family switched to x that direction's hours / mean hours: 312.51 CU for F1 to F2 and 418.16 CU for F2 to F1, at both plants | Owner decision; **Approved** | You chose 10 case prices on 2026-11-07, keeping the direction difference (option A). It replaced a rule scaled from theta x unit cost, which gave 1,086 and 7,507 CU at P1 and had no outside evidence. | Automated check confirms the formula from real M5 prices. No outside evidence for the multiple of 10. Used by Layer 4b. | E | Decides whether the Layer 4 plan switches. Results in docs/milp_formulation.md. |
| R10 | Starting setups: P1 on F1, P2 on F2 | Assumed; **Provisional** | A starting state is needed. | Automated check confirms exactly one per plant. Used by Layer 4b. | D | Moves base cost by up to 1.3% (588,299-595,843 CU). The plants return to about the same pattern when it's swapped. |

## Workforce

| ID | Assumption | Source and status | Why | Validation | Level | Effect |
|---|---|---|---|---|---|---|
| L1 | 3 shifts of 8 hours, available all week | Assumed; **Provisional** | A common shift pattern, and enough for all line-hour cases. | Automated check confirms line hours fit. No source was checked for the shift pattern. | E | Used by Layer 5: shifts of 8 hours, all available every day. |
| L2 | Crew 12; maximum workers 16, 16, 14 | Assumed; **Provisional** | Illustrative staffing. | Automated check confirms maximum is at least crew size. The crew sets overtime cost in this LP. No outside evidence. | E | Used by Layer 5: crew of 12 per running hour, at most 16, 16, 14 workers per shift. |
| L3 | Wage 25 CU per worker-hour | Assumed; **Provisional** | Illustrative. | No wage source was checked. | E | Used by Layer 5: regular labor 110,800 CU in the integrated plan. |
| L4 | Overtime pays 1.5 x the regular rate | Assumed; **Provisional** | Matches the US federal overtime rule. | Secondary sources agree on the FLSA's one-and-a-half rule. The DOL's own text wasn't read. | C | Tested: overtime isn't used in the base case, so no effect. |
| L5 | Overtime cap of 4 hours per plant per day | Assumed; **Approved in principle** | You approved paid overtime up to a cap. The 4 is my value. | Automated check in the LP validator confirms the cap holds. No outside evidence for 4. | E | Used by Layer 5: overtime only on days with an open shift (A4). |

## Fleet and transport

| ID | Assumption | Source and status | Why | Validation | Level | Effect |
|---|---|---|---|---|---|---|
| F1 | Truck capacity of 1,000 cases | Assumed; **Provisional** | About 26 pallets at about 38 cases each. | The 26-pallet figure is general knowledge and wasn't found in a source. Weight limits weren't checked. | E | Tested indirectly: truck cost per case divides by this, and adds 216,266 CU. |
| F2 | Fleet of 18 trucks | Derived; **Approved** | Mean need of 14.9 truck-days x 1.15, rounded up. | Automated check fails if the calculation stops giving 18. | D | Used by Layer 5: binding in the integrated plan, which uses all 18 trucks on its busiest day. |
| F3 | Premium trucks: up to 3 a day at 600 CU | Assumed; **Provisional** | Illustrative. | No outside evidence. | E | Used by Layer 5: the integrated plan hires none; the plan-then-truck plan hires 6 truck-days. |
| F4 | Trip cost = 150 CU + 2.50 CU per road mile | Assumed; **Provisional** | Reflects real trucking costs, treating 1 CU as about 1 USD. | ATRI's 2026 update puts 2025 costs at $2.336 per mile, from secondary coverage. 2.50 is close to that. The 150 fixed part has no source. | C | Tested: transport is 42% of base cost. |
| F5 | Handling cost of 0.25 CU per case | Assumed; **Provisional** | Illustrative. | No outside evidence. Small next to truck cost. | E | Small. |
| F6 | Trucks are always full when costing a case: trip cost / 1,000 | Assumed; **Approved** | You chose truck cost per case, which lets the LP see distance without integer trucks. | Automated test matches a hand calculation for D1-M1 (1.47 per case). Understates cost when trucks aren't full; Layer 5 corrects this. | D | Tested: 534,614 CU with it, 318,348 without. |

## Network and limits

| ID | Assumption | Source and status | Why | Validation | Level | Effect |
|---|---|---|---|---|---|---|
| N1 | Cities: plants at Salt Lake City and St. Louis; DCs at Phoenix and Kansas City; markets at Los Angeles, San Francisco, Dallas, Houston, Milwaukee | Assumed; **Provisional** | Markets fit M5's states; plants and DCs chosen so all lanes fit 1-2 days. | Automated check recalculates distances from coordinates. Not based on any real network. | D | Drives transport cost. Not tested. |
| N2 | Lanes run plant to DC and DC to market only, 14 in total | Assumed; **Provisional** | Matches slide 3's flow. | Automated check confirms all 14 exist and no others. | D | Direct lanes would lower cost. Not tested. |
| N3 | Road miles = great-circle miles x 1.2 | Assumed; **Provisional** | Common rule of thumb. | A rule-of-thumb source supports 1.2, but mostly for Europe and Asia. Ballou et al. (2002) has country factors, but it wasn't read, so no US value is confirmed. | C | Changes transport cost roughly in proportion. |
| N4 | Up to 1,000 road miles = 1 day; otherwise 2 days | Assumed; **Provisional** | Set to meet the 1-2 day brief. | Secondary sources give an 11-hour daily driving limit. At an assumed 60 mph, that is about 660 miles for one driver, so 1,000 miles a day implies two drivers. This is a known stretch. | C | A solo-driver rule would break the 1-2 day brief on long lanes. |
| N5 | Storage: 3 days of flow at plants, 7 at DCs, 2 at markets | Assumed; **Provisional** | Sized to each site. Markets raised to 2 days to fit ending stock. | Automated checks confirm opening and ending stock fit. No outside evidence. | E | Doesn't bind much here. |
| N6 | Dock limit = 2 x mean daily flow, but at least one full truck (1,000 cases) | Assumed; **Approved to include; truck floor approved 2026-11-07** | Allows a day of twice normal volume. | Automated check confirms each market's dock covers its peak forecast day. No outside evidence. The truck floor raised Houston from 563 to 1,000, your decision of 2026-11-07; no other site changed. A logged check confirms every receiving site can unload one full truck. | E | Tested: removing docks lowers cost 0.2%. |

## Inventory and service

| ID | Assumption | Source and status | Why | Validation | Level | Effect |
|---|---|---|---|---|---|---|
| I1 | Opening stock: 1 day of flow at plants, 3 days at DCs | Assumed; **Provisional** | A starting position is needed. | Automated checks confirm it fits storage and covers safety stock. No outside evidence. Sunk in this LP, so opening stock lowers the plan's cost. Layer 2 case values below zero show it's somewhat more than the plan wants. | E | Tested for DC stock: 75% lowers cost 0.30%; 50% raises it 0.35%; 125% raises it 1.25%. |
| I2 | Markets open with their day 1 forecast | Assumed; **Approved** | Your option B. Without it, day 1 can't be served and M2 misses its fill target. | Solve confirms the alternative of no supply is infeasible. Automated check confirms opening stock equals the forecast. It exactly covers day 1, so it's only a safe match for this deterministic LP. | D | Required for feasibility. |
| I3 | Nothing in transit on day 1 | Assumed; **Approved with I2** | Follows from choosing opening market stock over a pipeline. | Automated test confirms the pipeline is empty. | D | Small once markets have stock. |
| I4 | DC safety stock = 1.645 x pooled sigma x sqrt(2), required at day 21 | Assumed; **Approved in principle** | You required ending safety stock. The formula is the standard textbook form, with 1.645 matching a 95% cycle service level. | LP validator confirms the target is met. The formula's textbook source wasn't cited here, and it assumes roughly normal demand. Total is about 911 cases. | D | Tested with I5: ending stock adds 45,024 CU (9.2%). |
| I5 | Markets must end day 21 with 1 day of mean demand | Assumed; **Approved** | DC stock can't reach a market by day 22, so market stock is what prepares for day 22. You agreed. | LP validator confirms every market meets it. The lead-time logic is shown by hand example E1. Total is about 2,975 cases. | D | Tested with I4. |
| I6 | No daily market safety stock requirement | Decision; **Approved** | Forecasts are certain in this LP, so a daily floor adds cost with no benefit, and it would block stock from being used in a demand spike later. | Reasoning. Market stock is zero for days 6-19 in most series, as expected for a deterministic plan. | D | Revisit in Layers 6 and 8. |
| S1 | Fill-rate target of 0.95 per market | Published value, chosen; **Provisional** | One of the published service levels. | Published set read in Gruson et al., p. 18. LP validator confirms it's met. Never binds here: fill is 100%. | B | No effect in this LP. |
| S2 | Shortage penalty = 1 x real M5 price per case | Assumed; **Provisional** | Lost revenue, with no goodwill cost. | Prices are real. Automated check confirms the penalty exceeds worst landed cost. The multiple itself isn't validated. | D | No shortages occur, so no effect in this LP. |
| S3 | Prices are sales-weighted M5 prices over 364 training days x 12 | Derived; **Provisional** | Real prices, with no holdout data. | Generator stops if any sales lack a price. Only the case size is assumed. | A | Sets penalties. |

## Disruptions

| ID | Assumption | Source and status | Why | Validation | Level | Effect |
|---|---|---|---|---|---|---|
| O1 | Total outage probability of 20% | Assumed; **Approved** | You approved it. | Automated check confirms it. No data supports this value, so test it when Layer 6 runs. | E | Used from Layer 6. |
| O2 | All 6 plant-length combinations appear once | Assumed; **Approved** | Balanced by design. | Automated check confirms it. | D | Used from Layer 6. |
| O3 | Random, seeded start day, fully inside the horizon | Assumed; **Provisional** | No reason to favour any day. | Automated check confirms every outage is inside days 1-21. No outage history exists. | E | Used from Layer 6. |
| O4 | Plant hours fall to zero during an outage | Deck; **Provisional** | From the deck's speaker notes. | Automated check confirms the fraction is valid. | D | Used from Layer 6. |
| O5 | Outages are independent of demand, with at most one per scenario | Assumed; **Provisional** | Simplification. | Automated check confirms at most one. Independence isn't tested. | E | Used from Layer 6. |

## LP modelling

| ID | Assumption | Source and status | Why | Validation | Level | Effect |
|---|---|---|---|---|---|---|
| M1 | Demand is the point forecast, treated as certain | Default; **Accepted default** | Keeps the holdout unused. Uncertainty arrives in Layer 6. | Automated test confirms the LP uses no holdout rows. | D | Understates the need for buffers. |
| M2 | No outages in this LP | Task; **Fixed** | Task 2 excludes scenarios. | Model has no outage term. | D | Understates risk. |
| M3 | Goods in transit pay no holding cost | Default; **Accepted default** | The deck charges holding at nodes only. | Hand example E6 shows the effect. With truck cost, few cases use 2-day lanes, so it matters less. | D | Understates cost slightly. Not tested. |
| M4 | Shipments can't be sent if they'd arrive after day 21 | Default; **Accepted default** | Otherwise stock could be dumped on a truck to avoid holding cost. | LP validator and an automated test confirm no such shipment exists. | D | With ending stock, this is what prepares day 22. |
| M5 | Goods can be used the day they are made or arrive | Default; **Accepted default** | Matches the deck's balance equation. | Hand examples E1 and E2 confirm the timing. | D | A one-day delay would raise stock. Not tested. |
| M6 | Unmet demand is lost, not backlogged | Ruling; **Approved** | Ruling A8. | Model has no backlog variable. No shortages occur in the base case. | D | No effect in this LP. |
| M7 | Fill rate is measured per market, over both families and 21 days | Default; **Accepted default** | As written in the deck. | LP validator recalculates it from the tables. | D | No effect here: it never binds. |
| M8 | All variables are continuous | Task; **Fixed** | Task 2 requires it. | All 11 hand examples solve as expected. | D | Understates cost. Layers 4-5 add integers. |
| M9 | Both families take equal storage per case | Assumed; **Provisional** | The data has no volume per case. | No evidence. | E | Not tested. |
| M10 | 1 CU is treated as about 1 USD when comparing costs to prices | Assumed; **Provisional** | Published cost ranges are unitless, and prices are in USD. | No evidence. The published ranges don't state a currency. | E | Report relative comparisons, not dollar savings. |
| M11 | Costs are constant across the 21 days | Assumed; **Provisional** | The deck's cost symbols have no time index. Gruson et al. vary them over time. | Documented departure from the published recipe. | D | Removes any incentive from time-varying costs. |
| M12 | Demand experiments scale daily demand only; opening market stock and ending targets stay at base values | Assumed; **Provisional** | Tests a demand surprise after stock is already in place. | Automated test confirms all extra lost sales fall on day 1, where nothing else can arrive. Scaling these with demand would give a different result, which wasn't tested. | D | Raises the cost of higher demand. A 10% rise loses 322 cases on day 1. |
| M13 | Shadow prices are read from one HiGHS simplex solution | Method; **Provisional** | Solver duals are exact for the LP, but not always unique. | Limit prices are identical in a separately solved dual, and 24 of 24 match re-solves. 9 of 378 case values aren't unique; measured slopes confirm these are kinks. | A | Don't quote a single day 1 market case value. |
| M14 | Stock left on day 21 is valued at the cheapest cost to make each case and move it to where it sits; every plan reports it as a separate line and a net cost, next to its operating cost | Owner decision; **Approved** | You chose this on 2026-11-07, so the baseline isn't charged for goods it still owns, by one rule for every plan. Location matters: stock stranded at plants is worth less than at markets. | Unit tests check the values by hand. The optimized plans meet every day 21 target, which a logged check confirms. Never part of an objective: the Layer 4 bounds assume leftover stock earns nothing. | D | Reporting only. See docs/baseline.md. |
| M15 | Late delivery up to 3 days; penalties 0/2/4/7 CU per case | Owner's brief; **Approved** | Illustrative values from the Additional Task 1 brief, not market data. | Hand examples and unit tests confirm each delay is charged correctly. No outside evidence. | E | Additional Task 1; sensitivity at 0.5x and 2x in results/late_delivery. |
| M16 | Expected churn probability 0/2/5/12% for 0-3 days late | Owner's brief; **Approved** | Illustrative values from the brief. An aggregate expected-cost proxy; the model has no customer-level data. | Unit tests confirm the probabilities. No outside evidence. | E | Sensitivity at 0.5x and 2x. |
| M17 | CLV = 4 x contribution margin per case (market price minus mean unit cost) | Owner decision; **Approved** | Synthetic: roughly a month of repeat purchases lost if a customer leaves. No customer data exists. | Unit test confirms the formula. No outside evidence; 12 x margin tested as an alternative. | E | Sets the churn cost: 2-12% of about 104 CU (Food) or 188-196 CU (Household) per late case. |
| M18 | After the horizon, DC-to-market shipments sent within it may arrive up to 3 days late, only for outstanding demand | Owner decision; **Approved** | So demand due in the last days isn't counted lost only because the model can't see days 22-24. | Validator confirms arrivals after the horizon equal late deliveries after it, never exceed them day by day, and fit the docks. Fleet use after the horizon isn't checked. | D | In the base case, the only late deliveries are Dallas demand due on day 21. |
| M19 | Shortfall below a market's 95% target costs 1 x its demand-weighted price per case, on top of lost sales | Owner decision; **Approved** | Ruling A1 made the target soft in the stochastic layers; the owner set its size (S3). | Unit test and the validator recompute it from lost sales. No outside evidence. | E | Task 7 onward. |
| M20 | Regular truck trips are booked in stage 1 and paid whether used; extra trips need premium trucks | Owner decision; **Approved** | Regular fleet capacity is scheduled ahead; short-notice capacity is premium (S2). | Validator checks booked trucks fit the fleet and extra trips fit premium trucks. | D | Task 7. Gives truck recourse a real lead time. |
| M21 | Extra trips and premium trucks are continuous in stage 2 | Owner decision; **Approved** | Keeps each scenario's recourse tractable (S1). | Rounding check reports the cost of rounding up to whole trucks and whether the premium limit holds. | D | Understates truck recourse cost by the rounding amount, reported in truck_rounding.csv. |
| M22 | The EV problem uses mean demand and expected plant hours (1 - outage probability per plant-day) | Standard definition; **Fixed** | The textbook expected-value problem replaces every random parameter with its mean. | Unit test checks P1's day-13 hours = 28/30. | D | Defines EEV and VSS. |
| M23 | Task 7 is solved with CPLEX on another machine; HiGHS stays the solver for every earlier layer | Owner decision; **Approved** | HiGHS stalled at the root at 30 scenarios in every design probed. | Solver switch tested to match HiGHS on a test model; a self-check runs first on the CPLEX machine. | D | Earlier logged results unchanged. |
| M24 | CVaR at 95% of the full scenario cost; 90% also reported | Owner decision; **Approved** | The brief's level; the full cost includes the lost sales and penalties where outages hurt (C3, C4). | Hand example and RU-versus-direct checks. With 30 scenarios the 95% tail is 1.5 scenarios, hence the 90% report. | D | Task 8. |
| M25 | Risk-averse plans are chosen from a candidate pool (group plans per lambda, plus Task 7's plans) | Owner decision; **Approved** | The full 30-scenario model doesn't solve (C1). | Each lambda's choice has a proven lower bound over all plans, reported as a gap. | D | Task 8 results are good plans with proven gaps, not proven optima. |
| M26 | Independent solves run in parallel on the Ubuntu server | Owner decision; **Approved** | Cuts run time on a 32-core server. | Unit test: parallel and one-at-a-time runs give identical results. | D | Run time only. |
| M27 | Rolling horizon: 7-day window re-solved daily, day 1 carried out; forecast learns a smoothed actual/forecast ratio (0.3); outages known from their first day with their length | Owner decision; **Approved** | R1, R3: realistic information, tractable solves. | Unit tests: no look-ahead, window mapping, forecast update. | D | Task 9. |
| M28 | Experiments from scenario 2: demand x 1.0 / 1.15 / 0.85; P1 outage days 8-11; one realization each | Owner decision; **Approved** | R2: clear, controlled stress tests. | Checks confirm each experiment's demand and outage. | D | Results hold for these realizations only; no replications. |
| M29 | Customers served oldest-order-first within the grace period; siloed baseline labor = a full crew per shift needed | Default; **Provisional** | Simple, policy-neutral execution rules so all three policies are scored on one basis. | Unit tests on serving; one shared accounting. | E | Affects how late and lost cases are split, equally for all policies. |
| M30 | DP node D2/F1 with project costs; no lead time, lost sales, terminal value 0, 10-case grid; stochastic days independent | Default; **Approved** | Follows the deck's Layer 9 and the project data (P1-P3). | DP = MILP exactly on deterministic demand; grid twice as coarse within 1%; path simulation close to the expectation. | D | Task 10 Part A. |
| M31 | Scalability instances cut from or extended beyond the data, with the 95% target off; beyond 21 days the forecast repeats | Default; **Approved** | Measures computation only (P4, P5). | Each instance solved and its size recorded. | E | Task 10 Part B: synthetic horizons beyond 21 days. |

## Revised simplex benchmark

| ID | Assumption | Source and status | Why | Validation | Level | Effect |
|---|---|---|---|---|---|---|
| X1 | Small instance: P1, D2, M3, M5, F1, 6 days, with a 2-day lane | Assumed; **Delegated** | You left the size to me. It's small enough to read the iteration log, and it still has every constraint type. | An automated test confirms it needs Phase I and Phase II, has degenerate pivots, and has both lane lengths. Capacity binds on day 3. | D | Benchmark only. Doesn't affect the main LP. |
| X2 | Small instance sizing: line hours = 1.75 x hours per case x mean kept demand; DC opening 3 days and plant opening 1 day of kept demand; DC ending target scaled by kept demand share | Assumed; **Delegated** | Applies the full model's rules to the smaller demand. | Solved optimally by all solvers. Its costs aren't comparable with the full LP. | D | Benchmark only. |
| X3 | Tolerances: 1e-9 for reduced costs and pivots; 1e-7 for Phase I feasibility | Assumed; **Provisional** | Common practice for double-precision simplex, though no source was checked. | All known-answer problems and benchmarks pass at these values. Sensitivity to them wasn't tested. | D | Too loose could accept a wrong answer. Too tight could stall. |
| X4 | Anti-cycling switches to Bland's rule after 25 degenerate pivots in a row | Assumed; **Provisional** | Dantzig's rule is usually faster, but it can cycle in theory. | The cycling example solves to its known answer. The 25 is a judgement. | D | Affects speed, not the answer. |

## Sensitivity presets

| ID | Assumption | Source and status | Why | Validation | Level | Effect |
|---|---|---|---|---|---|---|
| P1 | Realistic holding = 25% a year of case price | Assumed; **Approved** | A common planning value. | Secondary sources put carrying cost at about 20-30% a year, citing APQC. Some report wider ranges. Primary benchmarks weren't read. | C | Tested: base falls 8.6% to 488,711 CU. |
| P2 | Realistic setup = 10 case prices | Assumed; **Approved** | Proportional to price, as you asked. | No outside evidence. Gives 5.2-8.5 days between setups. Layer 4b's plan switches every 3 to 8 days on each line. | E | Under this preset 4b makes 6 changeovers and costs 0.8% more than the LP. |
| P3 | Empirical error growth preset: 1.087 and 1.091 | Derived; **Approved** | Tests D10 using the backtest's own fit. | Measured on training data, with common random numbers so comparisons aren't affected by different draws. | A | Used from Layer 6. |
| P4 | Cost-share preset: unit production cost = 70% of the family's real M5 price, keeping the plants' relative gap; everything else as in the base data | Owner decision; **Approved** | You chose 70% on 2026-11-07. The published cost range makes products look very profitable (unit cost 4-20% of price), so the fill-rate target never binds. This tests realistic margins. | Automated check confirms each family's mean unit cost is 70% of its price. No outside source for 70%. | E | LP case in results/lp/cost_share_70. Most relevant from Layer 6, where the service target may bind. |

## Siloed baseline

| ID | Assumption | Source and status | Why | Validation | Level | Effect |
|---|---|---|---|---|---|---|
| W1 | Each market orders from its nearest DC, and each DC from its nearest plant: shortest lead time, then fewest road miles | Assumed; **Approved** | Siloed teams use fixed supply lines rather than re-routing. | Automated tests confirm the assignment. P1 supplies Phoenix and P2 Kansas City; Phoenix serves Los Angeles and San Francisco, and Kansas City serves the other three. | D | Week 5 baseline only. |
| W2 | Stock is reviewed daily; the reorder point covers forecast demand over lead time plus one review day, plus the approved safety stock (I4, I5) | Assumed; **Approved** | The textbook periodic-review reorder point, using targets you already approved. | Hand-checked trace confirms it. No outside evidence for the parameter choice. | D | Week 5 baseline only. |
| W3 | An order brings stock up to the reorder point plus 2 days of mean forecast demand | Assumed; **Approved** | A middle choice between daily top-ups and large batches. | Sensitivity at 1, 2, 3 and 5 days in results/baseline. No outside evidence. | E | Week 5 baseline only. |
| W4 | Trucks per lane per day = mean daily flow / 1,000 cases, rounded up, at least 1; every scheduled truck is paid | Assumed; **Approved** | Sizes the fixed schedule to normal volume, as a transport team planning alone would. | Gives 9 trucks a day, which with 1-day lanes uses all 18 trucks. Automated test confirms the sizing. | D | Week 5 baseline only. |
| W5 | Factories make what their DC is owed, up to line hours and overtime; if both products are owed, make the current one, then switch and end on the other; never make more than can be shipped or stored that day | Assumed; **Approved** | Make-to-order, your choice. One changeover a day at most, charged at R8 and R9. | Automated tests check sharing of scarce hours, overtime and changeovers by hand. | D | Week 5 baseline only. |
| W6 | Forecast days after day 21 use the horizon's mean forecast | Assumed; **Approved** | Reorder points near the end look past the horizon. | Affects only orders on the last days. Not tested. | E | Week 5 baseline only. |
| W7 | Orders are cut back to fit storage, and shipments to fit trucks and docks, shared in proportion to what's owed | Assumed; **Approved** | Keeps the plan physically possible without coordination. | The physical checks confirm storage, dock and truck limits hold. | D | Week 5 baseline only. |
| W8 | Nothing ships if it would arrive after day 21, but factories still make what is owed | Assumed; **Approved** | Same shipping rule as the LP. A silo doesn't plan for the horizon end. | Visible as plant stock on day 21. Ending stock is reported, not enforced. | D | Week 5 baseline only. |

## Findings to carry into the report

**1. The 1.25 growth ratio is imposed, not an M5 finding (D10).** Real fits are 1.087 and 1.091. Before SNAP was added they were 0.96 and 1.08.

**2. Limiting plant cost gaps doesn't guarantee changeovers (R1).** In the base plan both plants make both families on most days, and Layer 4b confirms it once changeovers cost 10 case prices (R9): 32 changeovers, 2.8% above the LP. Under the earlier, dearer R9 rule, the plan dedicated each plant to one family instead.

**3. The forecast still runs low on the holdout (D7).** Food is 5.3% low and Household 2.5% low. The cause isn't established, and the forecast wasn't tuned further, because that would invalidate the out-of-sample test.

**4. The published holding range is unrealistic at this scale (R2).** It's about 3-16% of price per day. The realistic preset shows the effect.

**5. Effective tightness differs from nominal C (R4).** C falls to 1.38, 1.61 and 1.84 against the forecast. Changeover time would tighten it further.

**6. Backtest spikes at h = 4, 11 and 18 are weekday effects, not horizon effects.** All origins fall on one weekday. The cause hasn't been investigated.

**7. The LP understates cost.** It has no setups, workers or whole trucks, and it assumes full trucks and free in-transit holding.

**8. The capacity bottleneck depends on assumptions (I4, I5, R2).** Layer 2 shows capacity is priced only on days 18-19, and those prices disappear without the ending-stock rule. Under the realistic-cost preset, they fall from a sum of 800 to 11 CU per line hour.

**9. The fill-rate constraint doesn't bind because of the cost data (R1, S2).** Unit costs from the published range are only 4-20% of real M5 prices, so serving always beats losing a sale. See `fill_rate_diagnostic.md`.

## Sources

Secondary sources are marked. Published details are in `references.md`.

- [Gruson, Cordeau and Jans (2018), working-paper PDF](https://chairelogistique.hec.ca/wp-content/uploads/2016/11/SLLS.pdf)
- [ATRI 2026 update, via FleetOwner (secondary)](https://www.fleetowner.com/operations/article/55392569/atri-report-breaks-down-class-8-truck-operating-costs-by-region-and-expense-category)
- [Hours of service summary, FMCSA](https://www.fmcsa.dot.gov/regulations/hours-service/summary-hours-service-regulations)
- [FLSA overtime, ADP summary (secondary)](https://adp.com/resources/articles-and-insights/articles/t/time-and-a-half.aspx)
- [Ballou, Rahardja and Sakai (2002), listing only](https://trid.trb.org/view.aspx?id=726009)
- [Straight-line to road distance factor, MapAtlas (secondary, not US-specific)](https://mapatlas.eu/es/blog/distance-as-the-crow-flies)
- [Carrying cost benchmarks, Cleverence (secondary)](https://www.cleverence.com/articles/for-business/how-do-you-calculate-inventory-carrying-cost-4827/)
