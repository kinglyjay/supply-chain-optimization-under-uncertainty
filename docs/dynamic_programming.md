# Task 10 Part A: dynamic programming for a single DC (Layer 9)

**In plain words:** NorthStar is shrunk to its simplest piece: one warehouse, one product, 21 days. Each morning it decides whether to order stock and how much. An order has a fixed truck cost; stock left at night costs holding; demand that can't be met is lost. The problem is solved **backwards from the last day**: first the best action on day 21 for every possible stock level, then day 20 knowing what day 21 will do, and so on (Bellman's principle). The result is a rule for every day and every stock level, which turns out to be the classic **(s, S) policy**: if stock is below s, order up to S; otherwise order nothing.

- **Code:** `src/northstar/dp/model.py` (DP, structure check, plan evaluation, simulation), `src/northstar/dp/milp.py` (the same problem as a MILP), `run_dp.py`
- **Results:** `results/dp/` (`comparison.csv`, `policy_structure.csv`, `plans.csv`, `parameters.csv`, `s_S_policy.png`, `policy_curves.png`)
- **Tests:** `tests/test_dp.py` (hand-worked examples, DP = MILP, structure detection)
- **Choices:** defaults following earlier rulings (`decisions.md`, "Task 10", provisional)

## 1. The instance (all from the project data)

| Item | Value | Source |
|---|---|---|
| Node | DC Central (D2), product Food (F1) | the DC with the largest flow; serves Dallas, Houston, Milwaukee (M3–M5) in the siloed network |
| Fixed order cost K | 863.52 CU per order | one P2–D2 truck trip (`lanes.cost_per_trip`) |
| Cost per case c | 6.3838 CU | P2's F1 production cost 6.1338 + handling 0.25 |
| Holding h | 4.7983 CU per case-day | D2's F1 holding cost |
| Lost-sale cost π | 30.9036 CU per case | demand-weighted price at M3–M5 |
| Order limit | 3,410 cases per day | D2's dock limit (3,412) on the grid |
| Storage | 11,940 cases | D2's storage limit (11,942) on the grid |
| Opening stock | 3,760 cases | D2's F1 opening stock (3,764.4) on the grid |
| Demand, deterministic | the forecast for M3–M5 F1, day by day | `demand_scenarios.forecast_cases` |
| Demand, stochastic | on each day, the 30 scenario values, equally likely (1/30), independent from day to day | Task 1 scenarios |
| Grid | stock and demand in steps of 10 cases (0 … 11,940: 1,195 states) | numerical choice; a 20-case grid changes cost by under 1% (checked) |

Simplifications, as in the deck's Layer 9:
- orders arrive the same day (no lead time);
- unmet demand is lost, as in every NorthStar layer;
- stock left after day 21 has no value (terminal value 0).

## 2. The model

| Element | Definition |
|---|---|
| **State** | I_t: stock at the start of day t, I_t ∈ {0, 10, …, 11,940} |
| **Decision** | x_t ≥ 0: cases ordered, x_t ≤ 3,410 and I_t + x_t ≤ 11,940. Equivalently, the order-up-to level y_t = I_t + x_t |
| **Transition** | I_{t+1} = (I_t + x_t − D_t)⁺ (unmet demand is lost) |
| **Cost of day t** | K·1[x_t > 0] + c·x_t + h·(I_t + x_t − D_t)⁺ + π·(D_t − I_t − x_t)⁺ |
| **Bellman equation** | V_t(I) = min over x of { K·1[x>0] + c·x + E[ h(I+x−D_t)⁺ + π(D_t−I−x)⁺ + V_{t+1}((I+x−D_t)⁺) ] } |
| **Terminal condition** | V_22(I) = 0 for all I |

**How it's computed.** For each day, backwards, G_t(y) = c·y + E[h(y−D)⁺ + π(D−y)⁺ + V_{t+1}((y−D)⁺)] is evaluated on every grid level y. Then:
- no order: V_t(I) = G_t(I) − c·I;
- order: V_t(I) = K − c·I + min over y ∈ (I, I + 3,410] of G_t(y).

The whole backward pass takes about 0.1 seconds.

**The comparison MILP** (`dp/milp.py`), with identical assumptions (same costs, limits, lost sales, no lead time, no terminal value):

```
min  Σ_t  K z_t + c x_t + h I_t + π u_t
s.t. I_t = I_{t−1} + x_t − d_t + u_t,   x_t ≤ Q z_t,   I_{t−1} + x_t ≤ I_max,   u_t ≤ d_t,
     z_t ∈ {0,1},   x, I, u ≥ 0
```

This is Wagner–Whitin's lot-sizing model with lost sales and capacity. With demand on the grid, its optimum lies on the grid (with z fixed, it's a network flow), so the DP and the MILP must agree.

## 3. Results

**DP against MILP** (`comparison.csv`):

| Case | Expected cost (CU) | Orders | Time |
|---|---:|---:|---:|
| Deterministic: DP | 200,134.37 | 19 | 0.1 s |
| Deterministic: MILP | 200,134.37 | 19 | 0.1 s |
| Stochastic: DP policy (exact expectation) | 211,096.73 | | 0.1 s |
| Stochastic: mean-demand MILP plan, followed rigidly (exact expectation) | 224,181.76 | 19 | |
| Stochastic: DP policy on the 30 actual scenario paths (average) | 211,035.76 | | |
| Stochastic: mean-demand plan on the 30 actual scenario paths (average) | 235,528.15 | | |

1. **With known demand, the DP and the MILP give exactly the same optimum (200,134.37) and the same 19 orders.** The MILP's order plan, costed with the DP's arithmetic, also gives 200,134.37. The two methods validate each other.
2. **With uncertain demand, the DP policy beats the best fixed plan by 13,085 CU (6.2%).** The DP decides each morning from the actual stock; the plan orders fixed amounts whatever happens. On the 30 actual scenario paths, which carry day-to-day patterns the independent-days model ignores, the gap is larger: 211,036 against 235,528 (11.6%). This is the single-node version of Task 9's finding that reacting to what happens pays.

**The policy is exactly (s, S) on every day.** On all 21 days, the optimal decision orders exactly when stock is below a reorder point s_t, and always up to the same level S_t. There are no exceptions on the grid, and the order limit never binds (`policy_structure.csv`). The levels change with each day's demand distribution:

| | Smallest | Largest | Typical |
|---|---:|---:|---:|
| s_t (reorder below) | 1,110 | 1,810 | about 1,400 |
| S_t (order up to) | 1,230 | 1,970 | about 1,500 |
| S_t − s_t | 90 | 160 | about 130 |

- **Why S − s is so small:** holding is very expensive here (4.80 CU per case-day, about 75% of a case's cost) compared with the fixed order cost (863.52, the price of holding only about 180 cases for a day). So it pays to order almost every day, in amounts close to one day's demand. With known demand, the MILP likewise orders on 19 of 21 days.
- **Why S sits near one day's demand:** with no lead time and daily review, S_t behaves like a newsvendor level for day t's demand. Its critical ratio is (π − c)/(π + h) = 24.52/35.70 ≈ 0.69, adjusted for the fixed cost.
- **Is this what theory predicts?** Scarf (1960) proved (s, S) optimality for backlogged demand with no order limit. Here demand is lost and orders are capped, so optimality isn't guaranteed by that proof, but the computed policy has the (s, S) form anyway. The structure check is exact, on the grid.

## 4. Limitations

1. **Days are treated as independent** in the stochastic DP; the 30 scenarios are really paths. The path simulation shows the policy still holds up (211,036 against an expected 211,097).
2. **No lead time** (the P2–D2 lane is really 1 day) and no value for stock after day 21, as in the deck's DP. With a 1-day lead time, the state would need the order in transit, and S would cover two days.
3. **One fixed cost per order,** up to the dock limit. In reality each 1,000-case truck is a separate trip; per-truck costs would give a stepped, non-(s, S) cost.
4. **A 10-case grid.** Halving the resolution (20-case grid) changed the expected cost by under 1%.
