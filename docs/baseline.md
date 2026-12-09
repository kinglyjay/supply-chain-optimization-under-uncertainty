# Week 5: siloed-rules baseline (provisional)

**In plain words:** this models how NorthStar works today, with separate teams. Factories, warehouses, markets and transport each follow their own simple rule, and nobody plans the whole network. Its cost is the "cost to beat" for the integrated model.

**Provisional:** the schedule makes this a first version. Week 9 re-costs it and the integrated model on one cost basis, with workers and real trucks. **Until then, don't claim savings from these numbers.**

- **Results:** `results/baseline/summary.md`
- **Code:** `src/northstar/baseline/`, run with `run_baseline.py`, after `run_milp.py`
- **Tests:** `tests/test_baseline.py`

## 1. The rules, as you chose them on 2026-11-07

| Team | Rule |
|---|---|
| **Factories** | Make what their DC has ordered and not yet received. If both products are owed, make the one the line is on, then switch once and make the other. Use overtime if needed, up to its cap. Never make more than can be shipped or stored that day |
| **Markets and DCs** | **Reorder point.** Check stock every day. If stock, counting goods on the way and orders not yet delivered, is at or below the reorder point, order back up to a target |
| **Transport** | **Fixed daily trucks.** Each lane in use runs a set number of trucks every day, sized to its average volume. Every scheduled truck is paid for, full or not. Whatever doesn't fit waits for the next day |

Nothing looks ahead, optimizes or coordinates. The baseline is a **simulation**, not an optimization model: it plays the rules out day by day.

### Each day, in order

1. Goods arrive at DCs and markets.
2. Markets sell from stock. Demand they can't meet is lost.
3. Markets check stock and order from their DC.
4. DCs ship what they can of what's owed, within truck and dock limits.
5. DCs check stock and order from their plant.
6. Plants make what's still owed, within line hours, overtime and changeover time.
7. Plants ship what they can, within truck and dock limits. Anything made that can neither ship nor fit in storage isn't made.
8. End-of-day stock is recorded and charged.

### The numbers behind the rules

```
reorder point = forecast demand over (lead time + 1 review day) + safety stock
target        = reorder point + 2 days of mean forecast demand
```

The safety stock is the target you already approved for day 21: one day of mean demand at markets (I5), and the formula stock at DCs (I4). A DC's forecast is the demand of the markets it supplies.

## 2. Details W1–W8 (approved 2026-11-07)

The three rules leave these details open. They were proposed as defaults, the same approach as D1–D7, and you approved all eight.

| ID | Detail | Default | Why |
|---|---|---|---|
| W1 | Who supplies whom | Nearest by lead time, then road miles. P1 → Phoenix → Los Angeles and San Francisco. P2 → Kansas City → Dallas, Houston and Milwaukee | Siloed teams keep fixed supply lines |
| W2 | Review and reorder point | Daily review; lead time + 1 day of forecast, plus the approved safety stock | The textbook periodic-review rule |
| W3 | How much to order | Up to the reorder point plus 2 days of mean demand | A middle choice; tested at 1, 2, 3 and 5 days |
| W4 | Trucks per lane | Mean daily volume ÷ 1,000 cases, rounded up, at least 1. This gives 9 trucks a day, which uses exactly the fleet of 18 on 1-day lanes | Sized to normal volume |
| W5 | Factory details | Make the current product first, then switch at most once a day. Changeovers cost and take time as in 4b (R8, R9) | Make-to-order, as chosen |
| W6 | Forecast past day 21 | The horizon's mean forecast | Late reorder points look past the horizon |
| W7 | Scarce stock, space or trucks | Shared in proportion to what each customer is owed | Fair, with no priorities |
| W8 | End of the horizon | Nothing ships if it would arrive after day 21, but factories still make what's owed | Same shipping rule as the LP; a silo doesn't plan for the horizon end |

## 3. How it was checked

| Test | Result |
|---|---|
| **Hand-checked trace:** a 5-day, one-plant example worked out by hand before coding, covering every day's stock, production and shipments | Matches exactly |
| Every simulated plan goes through the **same validators as the LP and MILP**: stock balances, no negative stock, capacity including changeover time, storage, docks, timing, the line-state walk, and cost recalculation | All 124 physical checks pass |
| Hand-costed trace | 785 CU, as worked out |
| 14 unit tests, including the factory, truck and storage rules, and fault injection | All pass |

**Service and ending stock are outcomes, not rules,** so they're reported rather than required.

**Two errors along the way, both caught by tests:**
- My first test expectations counted 105 cases shipped from the plant in the trace. Only 85 left it: the 20 made on day 5 couldn't ship. The code was right, so the tests were corrected.
- The 5-day order-size run broke plant storage by 84 cases. The factory rule had no storage limit, which was a real gap, so I added the rule "never make more than can be shipped or stored". The base results didn't change.

## 4. Results

All costs use the **per-case basis**, which is exactly the 4b objective, so they're directly comparable with the LP and 4b.

| Case | LP | 4b MILP | **Siloed baseline** | Baseline above 4b |
|---|---:|---:|---:|---:|
| Base, C = 1.75 | 534,614 | 549,590 | **1,345,917** | +144.9% |
| C = 1.5 | 537,624 | 555,808 | 1,324,352 | +138.3% |
| C = 2.0 | 533,981 | 547,444 | 1,355,322 | +147.6% |
| Realistic-cost preset | 488,711 | 492,773 | **621,766** | +26.2% |

![Cost comparison](../results/baseline/figures/cost_comparison.png)

### Where the money goes, base case

| Cost (CU) | 4b MILP | Siloed baseline |
|---|---:|---:|
| Production | 275,211 | 345,157 |
| Transport | 225,982 | 224,084 |
| Holding | 36,706 | **729,312** |
| Changeovers | 11,691 | 12,421 |
| Overtime | 0 | 34,943 |
| Lost sales | 0 | 0 |
| **Total** | **549,590** | **1,345,917** |

On the **whole-truck basis** (every scheduled truck paid in full), transport rises from 224,084 to 332,509 and the baseline costs 1,454,342. The 9 daily trucks run 200 trips, carry 67.5% of their space on average, and are full on 32 of 140 lane-days.

![Cost by part](../results/baseline/figures/cost_by_part.png)

### Behaviour, base case

| Measure | 4b MILP | Siloed baseline |
|---|---:|---:|
| Average network stock (cases) | 770 | 10,121 |
| Average DC stock | 255 | 5,451 |
| Cases produced | 56,754 | 70,444 |
| Changeovers | 32 | 34 |
| Overtime hours | 0 | 77.7 |
| Line use | 63.3% | 76.6% |
| Lost sales | 0 | 0 |
| Markets below their day 21 target | 0 | All 10 market-family pairs, 741 cases in all |
| Stock above last-day targets | 0 | 14,431 cases, all at plants and DCs |

![Inventory by tier](../results/baseline/figures/inventory_by_tier.png)

![Truck loads](../results/baseline/figures/truck_loads.png)

### Closing-stock value: what's left on day 21 is worth something

Your decision (M14): every plan reports the value of the stock it still holds on day 21, as a separate line, by one rule. Each case is worth **the cheapest cost to make it and move it to where it sits**. So a case at a factory counts for its making cost only, and a case at a market also counts the trucking to get it there. **Net cost** = operating cost − closing-stock value. Operating cost stays the headline. This is reporting only, and never part of any model's objective.

| Case | Plan | Operating cost | Closing-stock value | Net cost | Stock above targets (cases) | Service gap (cases) |
|---|---|---:|---:|---:|---:|---:|
| Base | LP | 534,614 | 29,769 | 504,845 | 0 | 0 |
| Base | 4b MILP | 549,590 | 29,769 | 519,821 | 0 | 0 |
| Base | **Siloed baseline** | 1,345,917 | 110,825 | **1,235,092** | 14,431 | 741 |
| Realistic | LP | 488,711 | 29,769 | 458,942 | 0 | 0 |
| Realistic | 4b MILP | 492,773 | 29,769 | 463,004 | 0 | 0 |
| Realistic | **Siloed baseline** | 621,766 | 110,825 | **510,941** | 14,431 | 741 |

On net cost, the baseline is **+137.5%** above 4b on base costs (against +144.9% on operating cost), and **+10.4%** on the realistic preset (against +26.2%).

The LP and 4b end exactly at the day-22 targets, so their stock is worth the same. The baseline holds 3.7 times as much value, but in the wrong places: a lot of it sits at factories and DCs, while every market is short. That's why the **service gap** is shown as its own column: a value line can't say the markets are ready for day 22 when they aren't.

### Order size (W3)

| Order size | Per-case cost | Holding | Changeovers | Average stock |
|---:|---:|---:|---:|---:|
| 1 day | 1,252,974 | 661,263 | 33 | 9,162 |
| **2 days (default)** | **1,345,917** | 729,312 | 34 | 10,121 |
| 3 days | 1,426,730 | 808,691 | 32 | 11,260 |
| 5 days | 1,515,416 | 885,137 | 28 | 12,275 |

No market loses a sale at any order size.

## 5. What the results show

These are my reading of the numbers, for you to judge.

**1. The silo serves every customer, but holds far too much stock.** Fill is 100% everywhere, yet network stock averages 10,121 cases against 770 in the 4b plan. Every reorder point adds safety stock and lead-time cover, and each layer orders in batches on top of what the layer below already holds. So stock piles up, mostly at the DCs.

**2. Most of the gap is holding cost, which comes from the published holding range.** Holding is 729,312 of the 1,345,917 CU. The published range (R2) is unrealistic at this scale, 3–16% of price per day, so it punishes stock heavily. **Under the realistic preset, the gap shrinks from +144.9% to +26.2%, and to +10.4% once leftover stock is valued.** That's the most defensible estimate so far of what the silo costs, and it's much smaller than the headline.

**3. The silo makes 13,690 more cases than needed, in the wrong places.** Lumpy orders and day 21 production leave 14,431 surplus cases at plants and DCs, while every market ends below its day-22 target. That stock still has value, so the closing-stock line credits it: 110,825 CU against 29,769 for the optimized plans. Even after that credit, the silo costs much more, and its markets still aren't ready for day 22.

**4. Lumpy orders cause overtime.** DCs order in batches of up to about 4,600 cases, so factories hit their limits and use 77.7 overtime hours, against none in 4b.

**5. Fixed trucks waste space and still bottleneck.** On average they run two-thirds full, yet the P2 to Kansas City trucks are full on most days, holding stock back at P2.

**6. Capacity hardly matters to the silo.** C changes its cost by under 2%, because the rules don't respond to cost.

**7. Smaller orders help, but not much.** Ordering 1 day of demand at a time instead of 2 saves 7%. Even then, the baseline costs 2.3 times the 4b plan on base costs.

## 6. Limits

- **Provisional.** The schedule keeps savings claims for Week 9, when both sides are costed the same way, with workers and whole trucks.
- **Day 21 stock:** the closing-stock line values it, but the integrated models are required to hit the day-22 targets while the baseline isn't. The service gap (741 cases) shows that difference but doesn't price it.
- **Demand is the point forecast,** the same as the LP and MILP. Under uncertainty, the silo's buffers might help it, which is a question for Layer 6.
- **W1–W8 are approved, but none has outside evidence.** W3, the order size, matters most (section 4).
- **The transport team's cost on the per-case basis assumes full trucks,** like the LP. The whole-truck basis is shown alongside.
