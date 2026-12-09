# Task 10 Part B: scalability

**In plain words:** how fast do NorthStar's models get harder as they grow? Instances were grown one dimension at a time from the full 21-day case, each solved once with HiGHS and a 2-minute limit. Size, time, gap and peak memory were recorded.

- **Code:** `src/northstar/scalability.py` (instance building, memory measurement), `run_scalability.py`
- **Results:** `results/scalability/scalability.csv`, `size_vs_performance.png`
- **Choices:** P4, P5 in `decisions.md` (provisional)

**Models:**
- **Deterministic dimensions:** the 4a lot-sizing MILP (setups), the MILP layer that handles any number of products.
- **Scenario dimension:** the Task 7 two-stage stochastic model (Layer 5 per scenario, with nonanticipativity).

The 95% target is off in these instances, so cut-down networks can't be infeasible: the point is computation. Horizons beyond 21 days repeat the forecast (synthetic). Memory is the process's peak resident memory above its level before the build; HiGHS runs in-process.

## Results

| Instance | Variables | Constraints | Integers | Status | Gap | Seconds | Peak MB |
|---|---:|---:|---:|---|---:|---:|---:|
| Horizon 7 days | 420 | 383 | 28 | optimal | 0.00% | 1.8 | 22 |
| Horizon 14 days | 882 | 747 | 56 | optimal | 0.01% | 8.0 | 28 |
| Horizon 21 days | 1,344 | 1,111 | 84 | optimal | 0.01% | 42.2 | 53 |
| Horizon 28 days | 1,806 | 1,475 | 112 | time limit | 0.37% | 120.2 | 42 |
| Horizon 42 days | 2,730 | 2,203 | 168 | time limit | 0.73% | 120.3 | 147 |
| 1 market | 696 | 595 | 84 | optimal | 0.005% | 1.5 | 11 |
| 2 markets | 858 | 724 | 84 | optimal | 0.009% | 5.7 | 24 |
| 3 markets | 1,020 | 853 | 84 | optimal | 0.008% | 19.8 | 41 |
| 4 markets | 1,182 | 982 | 84 | optimal | 0.01% | 47.5 | 45 |
| 5 markets | 1,344 | 1,111 | 84 | optimal | 0.01% | 39.1 | 51 |
| 1 product | 693 | 768 | 42 | optimal | 0.004% | 3.2 | 19 |
| 2 products | 1,344 | 1,111 | 84 | optimal | 0.01% | 39.1 | 32 |
| 1 plant | 1,119 | 964 | 42 | optimal | 0.01% | 4.7 | 35 |
| 2 plants | 1,344 | 1,111 | 84 | optimal | 0.01% | 39.0 | 51 |
| 1 DC | 1,028 | 1,025 | 84 | optimal | 0.009% | 15.0 | 49 |
| 2 DCs | 1,344 | 1,111 | 84 | optimal | 0.01% | 39.1 | 114 |
| 1 scenario (two-stage) | 4,110 | 3,296 | 712 | time limit | 8.99% | 120.4 | 128 |
| 2 scenarios | 7,680 | 6,592 | 884 | time limit | 24.70% | 120.7 | 38 |
| 3 scenarios | 11,250 | 9,888 | 1,056 | time limit | 21.81% | 121.0 | 229 |
| 5 scenarios | 18,390 | 16,484 | 1,400 | time limit | 16.21% | 121.7 | 161 |
| 10 scenarios | 36,240 | 32,970 | 2,260 | time limit | 24.66% | 126.7 | 156 |

## What it shows

1. **Size grows linearly; time grows much faster.**
   - **Horizon:** size rises in proportion (7 → 42 days is 6.5× the variables), but solve time grows faster still. It's 1.8 s at 7 days, 42 s at 21, and by 28 days the solver can't prove optimality within 2 minutes.
   - **Markets:** each market adds only 162 variables, yet solve time rises from 1.5 s to about 40–48 s.
2. **Whole-number decisions drive difficulty more than size does:**
   - **One product versus two:** halving the setups cuts the time from 39 s to 3 s.
   - **One plant versus two:** 39 s against 4.7 s, for the same reason.
   - **One DC versus two:** removing a DC barely changes the setup count, so its effect is smaller (15 s against 39 s).
3. **Scenarios are the hardest dimension by far.** Even one scenario of the two-stage model (Layer 5 with whole trucks and workforce: 712 integer variables) can't be closed to under 9% in 2 minutes. With 2–10 scenarios the gap stays at 16–25%. This is the same wall Tasks 7 and 8 hit with CPLEX at 30 scenarios, and why they used the group method and proven bounds.
4. **Memory is not the constraint:** peak memory stays under 230 MB at this scale. The limit is solver time, which grows with the number of integer decisions and with the coupling between them.

Together with Task 9's CPLEX sweep (Layer 5 with late delivery: 7 days optimal in 9 s, 14 days 1.6%, 21 days 2.4% after 10 minutes), this answers research question 6: **solve time and gap grow far faster than model size, driven by integer decisions and scenario coupling.**

## Limitations

- **One solve per instance,** with a time limit, on a shared 12-core laptop with HiGHS. Times are indicative, not benchmarks.
- **The dimensions vary one at a time,** from the full case, so combined growth isn't measured.
- **Horizons beyond 21 days are synthetic** (the forecast repeats).
