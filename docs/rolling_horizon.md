# Task 9 (Layer 8): rolling-horizon control and operational simulation

**In plain words:** the earlier plans were made once, in advance. Here NorthStar plans the way a real planner would. **Every morning** it looks at what has actually happened (stock, trucks on the road, customers still waiting, any breakdown), updates its forecast, plans the next 7 days, **carries out only today's part**, and repeats tomorrow. The simulation runs this for 21 days against a "real" month, and compares it with two alternatives: following one plan made on day 0, and the siloed rules of separate teams.

- **Code:** `src/northstar/rolling/` (`window.py` the planning model from the current state, `simulator.py` carrying out a day and keeping the accounts, `policies.py` the three policies, `experiments.py`, `reporting.py`), `run_rolling.py`, `run_task9.py` (`N_JOBS`), `run_research.py`
- **Results:** `results/rolling/`, `results/research/`
- **Decisions:** `decisions.md`, "Task 9" (R1–R4)
- **Research answers:** `research_conclusions.md`
- **Status:** solved. Run 1 used CPLEX on the 12-core machine on 2026-11-10 (3 experiments at a time, 0.99 hours; `results/rolling/run1/`). All 62 checks passed there, and again when re-checked on the main machine. **All 105 daily rolling solves were optimal** (gap ≤ 0.1%), with a median of 10 seconds each. The one-shot plan: 738,221.18 after 30 minutes, gap 2.3%.

## Results (run 1)

**Total realized cost** (CU; operating + late delivery + churn + lost sales), the same realized demand and outages for each policy:

| Experiment | Rolling horizon | One-shot | Siloed rules | Rolling vs one-shot | Rolling vs siloed |
|---|---:|---:|---:|---:|---:|
| Normal | **768,873** | 817,384 | 1,608,821 | −48,511 (−5.9%) | −52.2% |
| High (+15%) | **863,117** | 1,367,682 | 1,665,372 | −504,565 (−36.9%) | −48.2% |
| Low (−15%) | **672,752** | 1,075,611 | 1,612,859 | −402,858 (−37.5%) | −58.3% |
| Outage (P1, days 8–11) | **769,957** | 1,053,464 | 1,554,856 | −283,507 (−26.9%) | −50.5% |
| Combined | **901,124** | 1,548,683 | 1,657,549 | −647,559 (−41.8%) | −45.6% |

**Service:**

| Experiment | Eventual fill (rolling / one-shot / siloed) | On-time fill (rolling / one-shot / siloed) | Lost cases (rolling / one-shot / siloed) |
|---|---|---|---|
| Normal | 100% / 99.45% / 99.61% | 91.2% / 90.4% / 99.6% | 0 / 374 / 261 |
| High | 100% / 91.13% / 98.24% | 88.9% / 28.5% / 98.2% | 0 / 6,906 / 1,370 |
| Low | 100% / 100% / 99.93% | 92.6% / 100% / 99.9% | 0 / 0 / 40 |
| Outage | 100% / 94.39% / 98.52% | 88.6% / 72.8% / 98.5% | 0 / 3,795 / 1,000 |
| Combined | 100% / 85.03% / 96.81% | 78.4% / 26.9% / 96.8% | 0 / 11,655 / 2,482 |

**Operations** (rolling / one-shot / siloed):
- **Average inventory:** about 1,000–1,650 cases for rolling and 560–6,800 for one-shot, against 9,000–11,000 for the siloed rules.
- **Changeovers:** 20–24 / 15–17 / 28–39.
- **Overtime:** 1–31 / 6–10 / 53–74 hours.
- **Truck utilization:** 81–91% / 86–87% / 58–74%.
- **Plan changes (rolling only):** 9,000–14,400 cases of next-day production changed over the month, plus 2–5 changeovers.

**What the results show.**
1. **Rolling-horizon replanning was cheapest in all five experiments, with 100% eventual fill and no lost sales in any of them.** Its advantage over the one-shot plan is small in a normal month (5.9%) and large whenever reality departs from the forecast: 27% with the outage, 37–38% for high or low demand, 42% for both together. This holds for these five realized months (one realization each), not as a general guarantee.
2. **Why the one-shot plan fails.** It never reacts:
   - **High demand:** it runs out and loses 6,906 cases, worth 682,083 in shortage cost.
   - **Low demand:** it keeps producing and shipping for the forecast, so stock piles up at markets (average 6,791 cases, 419,504 in holding).
   - **Outage:** it can't make up for the lost days, losing 3,795 cases.
   
   Rolling sees each change the next morning and adjusts production, shipments and staffing.
3. **The siloed rules cost about twice as much** as rolling (46–58% more), and more than the one-shot plan in every experiment. They hold 9,000–11,000 cases of stock to protect service, and holding is expensive in this data (R2). They have the best on-time fill (97–100%), because they never deliberately deliver late: they serve from large stocks or lose the sale. Rolling instead uses late delivery as a cheap buffer: 78–93% on time, 100% within 3 days.
4. **Rolling is nervous but tractable.** It changes 9,000–14,000 cases of the next day's production over a month, 14–25% of what it makes (most in the low-demand month). That's the price of reacting, and a real plant might limit how much the next day's plan may change. Each daily solve takes about 10 seconds.

**Scalability sweep (Layer 5 with late delivery, CPLEX, 10-minute limit):**

| Horizon | Variables | Constraints | Result |
|---|---:|---:|---|
| 7 days | 1,069 | 865 | optimal (0.10%) in 9 s |
| 14 days | 2,133 | 1,656 | 1.55% gap at 10 min |
| 21 days | 3,197 | 2,447 | 2.43% gap at 10 min |

Doubling the horizon from 7 to 14 days turns a 9-second optimal solve into a 1.6% gap after 10 minutes. That's why the 7-day rolling window (R1) solves to optimality every day.

Figures: `results/rolling/run1/figures/` (total cost, fill rate, lost sales, cumulative cost by day).

## 1. The simulation, day by day

For each day τ = 1 … 21 (rolling policy):

| Step | What happens | Information used |
|---|---|---|
| 1. State | Stock at every plant, DC and market; shipments on the road; the setup of each line; trucks still out; customers still waiting | Exact, from yesterday |
| 2. Forecast | Original forecast × a smoothed ratio of actual to forecast for each market and family: r ← 0.7 r + 0.3 × actual/forecast (R3) | Demand up to yesterday only |
| 3. Outages | Outages that have started, with their length (R3) | Never future outages |
| 4. Plan | Layer 5 with late delivery over days τ … τ+6, cut at day 21 (R1): `window.build_window_model` | The forecast, never realized demand |
| 5. Do today | Today's production, shipments, shifts and trucks are carried out; today's real demand is served | Realized demand, revealed during the day |
| 6. Update | Stock, pipeline, line setup, backlog, trucks; then the forecast learns from today | |

**The planning window (`window.py`)** is Layer 5 for the next 7 days, starting from the real state:
- opening stock and shipments already on the road, arriving on their real days;
- the line's current setup;
- trucks sent earlier that are still out, which reduce fleet availability;
- known outages, which scale hours and overtime to 0;
- **customers still waiting.** They can be served within what's left of their 3-day grace period, at the penalty and churn of their total delay, or lost.

It uses the soft 95% target (A1, S3) and late delivery (Additional Task 1).

**Terminal conditions.** Each window must end with the approved ending-stock targets: safety stock at DCs and about a day of demand at markets. So a plan can't make itself cheap by emptying stock at the end of its window. Shipments may still arrive up to 3 days after the window to serve waiting customers (the backlog-only rule).

**No look-ahead.** The planner sees only the forecast, demand up to yesterday, and outages that have started. A unit test confirms the window's demand is exactly the forecast passed in.

## 2. Carrying out a day (`simulator.py`), the same for every policy

1. Shipments due today arrive.
2. Plants produce the plan's quantities, scaled down if an outage removes hours (R4). A line whose real setup differs from the plan's pays a changeover to align; that only happens to the one-shot plan, after a missed changeover.
3. Plants, then DCs, ship the plan's quantities, limited to stock on hand and shared in proportion (R4). Trucks: whole trucks for what's actually sent. Trucks still out count against the fleet of 18; any beyond are premium trucks.
4. Markets serve customers **oldest order first**: waiting customers within their grace period, then today's demand. What can't be served waits, and is lost once 3 days late.
5. End-of-day stock is held. After day 21, shipments still on the road serve waiting customers for up to 3 more days; the rest is lost.

**One accounting for all three policies:** production, changeovers, labor (workers paid as rostered), overtime, handling, truck trips, premium trucks, holding, late delivery, churn and lost sales, all at the prices every model uses.

## 3. The three policies

| Policy | How it plans | Solves |
|---|---|---|
| **Rolling horizon** | Re-plans every morning over 7 days from the real state and the updated forecast; carries out day 1 | 21 per experiment, 5 min each |
| **One-shot** | Plans all 21 days once, on day 0, from the original forecast with no outages known; then follows the plan as far as physically possible (R4) | 1 in total (the same plan for every experiment), 30 min |
| **Siloed rules** | The approved Week 5 rules: reorder points from the original forecast, fixed daily trucks, make-to-order, unmet demand lost at once. Labor = a full crew for each shift needed | None |

## 4. Experiments (R2)

All five start from **scenario 2**, the lower median of the 24 no-outage scenarios by total demand (67,710 cases). Each policy faces exactly the same realized demand and outages.

| Experiment | Demand | Outage |
|---|---|---|
| Normal | scenario 2 | none |
| High | × 1.15 | none |
| Low | × 0.85 | none |
| Outage | scenario 2 | P1 down on days 8–11 |
| Combined | × 1.15 | P1 down on days 8–11 |

## 5. Measures recorded (`results/rolling/summary.csv`)

- **Costs:** total realized cost (operating + service), production, labor (regular + overtime), transportation (handling + trips + premium), holding, and shortage (late + churn + lost sales).
- **Service:** eventual and on-time fill rates, lost sales.
- **Operations:** average inventory, setups (changeovers), overtime hours, truck utilization (cases ÷ truck capacity sent).
- **Plan changes:** cases of today's production that differ from what yesterday's plan said for today, plus changeovers added or removed.
- **Solver:** solves, time and largest gap.

Also: `daily.csv` (every policy, every day), `rolling_solves.csv`, `plan_changes.csv`, `scalability.csv`, and figures (`total_cost.png`, `fill_rate.png`, `lost_sales.png`, `cumulative_cost.png`).

## 6. Checks

- **Experiments:** the base scenario is the lower median by rule; each experiment's demand is exactly scenario 2 × its multiplier; outages last 2–4 days inside the horizon.
- **Baseline regression:** on the forecast with no outage, the extended siloed baseline reproduces Week 5's lost sales exactly. Week 5's own results are unchanged.
- **Accounts, for every experiment and policy:**
  - cases in = cases out (opening stock + pipeline + production = delivered + closing stock);
  - every case of demand is served on time, late, or lost exactly once;
  - the demand faced equals the experiment's realized demand;
  - the rolling plan solved on all 21 days.
- **Unit tests** (`tests/test_rolling.py`, worked by hand): oldest-first serving; loss after 3 days; an outage stopping a plan's production; shipments limited to stock; premium trucks; the window starting from the real state; no look-ahead; the forecast update; and a tiny end-to-end rolling run that balances exactly.

## 7. Limitations

1. **One realization per experiment.** Differences between policies are for these months only, with no replications or confidence intervals.
2. **Execution rules are simple and policy-neutral:** oldest-first serving, proportional sharing, a full crew per shift for the baseline. They affect all policies alike, but other rules would give somewhat different numbers.
3. **Window solves stop at 5 minutes,** so each daily plan carries a gap (reported). A better solver or longer limits could change the rolling policy's results.
4. **Same-day decisions:** each morning's plan decides that day's shifts. Real rosters are usually set further ahead.
5. **The execution doesn't enforce storage limits:** overflow is simply held and paid for. The one-shot plan's low-demand pile-up (about 6,800 cases at markets) would exceed real storage, so its true cost there would be even worse.
6. **The one-shot plan is deliberately not re-planned.** A one-shot plan re-solved weekly would sit between the two.
