# Layer 3: revised simplex from scratch

An educational implementation, not a replacement for HiGHS. It works on the LP only, never the MILP.

- **Code:** `src/northstar/simplex/` and `matlab/northstar_simplex_benchmark.m`
- **Run:** `.venv\Scripts\python.exe run_simplex.py`
- **Verification and iteration log:** `results/simplex/verification_report.md`

## Main results

All solvers agree on every instance, to within 4e-10 CU, and no decision variable differs.

| Instance | Rows × variables | Objective (all solvers) | Python simplex | HiGHS simplex | HiGHS interior point | MATLAB simplex |
|---|---:|---:|---:|---:|---:|---:|
| Small | 95 × 62 | 65,005.6155 | 0.016 s | 0.012 s | 0.014 s | 0.093 s |
| Medium | 355 × 392 | 172,009.3941 | 1.36 s | 0.040 s | 0.053 s | 2.68 s |
| Complete LP | 1,027 × 1,260 | 534,614.3314 | 64.8 s | 0.114 s | 0.159 s | Not run |

## 1. The theory

### Standard LP form

Every LP can be written as:

```
min c'z    subject to    A z = b,   z ≥ 0,   b ≥ 0
```

`A` has `m` rows and `n` columns, with `n ≥ m`. Three steps get there:

| Original | Becomes | Extra variable means |
|---|---|---|
| `a'x ≤ b` | `a'x + s = b`, `s ≥ 0` | **Slack:** unused room |
| `a'x ≥ b` | `a'x − s = b`, `s ≥ 0` | **Surplus:** amount above the minimum |
| `b < 0` | Multiply the row by −1, which flips `≤` and `≥` | |
| Free `x` | `x = x⁺ − x⁻`, both `≥ 0` | |

### Basic and non-basic variables

At any step, `m` variables are **basic**, and they may be non-zero. The other `n − m` are **non-basic**, fixed at zero. Write `z = (z_B, z_N)` and `A = [B N]`.

### Basis matrix

`B` is the square `m × m` matrix of the basic variables' columns. It must be invertible.

### Basic feasible solution

Setting `z_N = 0` leaves `B z_B = b`. If that gives `z_B ≥ 0`, this is a **basic feasible solution**. Geometrically, it's a corner of the feasible region. If an LP has an optimum, then some corner is optimal, which is why simplex only needs to move between corners.

If a basic variable equals zero, the solution is **degenerate**. A pivot can then move zero distance.

### Simplex multipliers

Solve:

```
B' y = c_B
```

`y` gives the value of each row's right-hand side at the current basis. At optimality, these are the shadow prices from Layer 2.

### Reduced costs

```
r_j = c_j − y' A_j
```

This is the change in cost per unit of raising non-basic variable `j`: its direct cost, minus the value of the resources it uses. Basic variables always have `r_j = 0`.

### Entering-variable selection

Any `j` with `r_j < 0` lowers cost. This code uses:
- **Dantzig's rule:** pick the most negative `r_j`. It's usually fast, but can cycle.
- **Bland's rule:** pick the lowest-index `j` with `r_j < 0`. It can't cycle, but it's often slower. The Python code switches to it after 25 degenerate pivots in a row, and the MATLAB code always uses it.

### Leaving-variable selection and the minimum ratio test

Solve `B d = A_j`. Raising the entering variable by `θ` changes the basic variables to `z_B − θ d`. Any with `d_i > 0` falls, so the limit is:

```
θ = min { z_Bi / d_i : d_i > 0 }
```

The variable reaching zero first **leaves**. This is what keeps the solution feasible. Ties go to the lowest variable index.

### Optimality conditions

Stop when every `r_j ≥ 0`. No move can lower cost, and since the LP is convex, a corner with no improving move is the global optimum. Then `y` is dual feasible, and primal and dual objectives are equal.

### Unboundedness and infeasibility

- **Unbounded:** if `r_j < 0` and no `d_i > 0`, then raising variable `j` lowers cost forever.
- **Infeasible:** detected in Phase I, below.

## 2. The algorithm

**Phase I** finds a feasible corner when no obvious one exists. Slacks from `≤` rows can start basic. Every other row gets an **artificial** variable, and simplex minimizes their sum:

```
min Σ artificials    subject to    A z + I a = b,   z, a ≥ 0
```

- If the minimum is above zero, no feasible point exists, so the LP is **infeasible**.
- If it's zero, the current basis is feasible for the real problem. Any artificial still basic at zero is pivoted out. If that isn't possible, its row is redundant and gets removed.

**Phase II** runs simplex on the real costs, starting from that basis. Artificials can't re-enter.

**Each iteration:**

| Step | Calculation | Why |
|---|---|---|
| 1 | Solve `B z_B = b` | Current values |
| 2 | Solve `B' y = c_B` | Multipliers |
| 3 | `r = c − A'y` | Pricing |
| 4 | Stop if all `r_j ≥ 0` | Optimal |
| 5 | Pick entering `j` | Improve |
| 6 | Solve `B d = A_j` | Direction |
| 7 | Stop if all `d_i ≤ 0` | Unbounded |
| 8 | Ratio test | Keep feasible |
| 9 | Swap in the basis | Basis update |

**Why "revised":** the tableau method updates a whole table at each pivot. Revised simplex keeps only the original `A` and which columns are basic, and it solves small systems as needed.

**Numerical stability:** no inverse is ever calculated. Each solve uses `numpy.linalg.solve`, which is LU factorization with partial pivoting. MATLAB's backslash does the equivalent.

**Basis updates** swap one index in the basis list, and `B` is refactorized fresh each iteration. That keeps rounding errors from accumulating, but it costs `O(m³)` per iteration, which is the main reason this code is slow on big models. Real solvers update a sparse factorization instead.

## 3. A worked example, by hand

```
min −3x − 5y    s.t.   x ≤ 4,   2y ≤ 12,   3x + 2y ≤ 18,   x, y ≥ 0
```

Standard form adds slacks `s1, s2, s3`, which give a starting basis, so no Phase I is needed.

**Iteration 1.** Basis `{s1, s2, s3}`, so `B = I`.
- Values: `s = (4, 12, 18)`. Cost 0.
- `y = (0, 0, 0)`, so `r_x = −3` and `r_y = −5`.
- `y` enters, with the most negative reduced cost.
- `d = (0, 2, 2)`. Ratios: `12/2 = 6` and `18/2 = 9`, so `θ = 6` and `s2` leaves.
- Cost: `0 − 5 × 6 = −30`.

**Iteration 2.** Basis `{s1, y, s3}`.
- Values: `s1 = 4`, `y = 6`, `s3 = 6`.
- `B'y = c_B` gives multipliers `(0, −2.5, 0)`.
- `r_x = −3`, and `r_s2 = 2.5`. So `x` enters.
- `B d = A_x` gives `d = (1, 0, 3)`. Ratios: `4/1 = 4` and `6/3 = 2`, so `θ = 2` and `s3` leaves.
- Cost: `−30 − 3 × 2 = −36`.

**Iteration 3.** Basis `{s1, y, x}`.
- Values: `x = 2`, `y = 6`, `s1 = 2`.
- Multipliers: `(0, −1.5, −1)`.
- `r_s2 = 1.5` and `r_s3 = 1`, both non-negative. **Optimal at cost −36.**

Check: `3(2) + 2(6) = 18`, and `2(6) = 12`, so both are binding. The multipliers say one more unit of those right-hand sides saves 1.5 and 1, while the first row has spare room and is worth 0. The code reproduces all of this in `tests/test_simplex.py`.

## 4. How it was tested

**Known answers (all pass):**

| Problem | What it tests | Known answer |
|---|---|---|
| Worked example above | Phase II, duals | −36 at (2, 6) |
| `min 2x + 3y`, `x + y ≥ 4`, `x + 3y ≥ 6` | Surplus, Phase I | 9 at (3, 1) |
| Equality row | Artificials | 4 |
| Negative right-hand side | Row flip, dual sign | 2 |
| Free variable | Variable split | 3 |
| Redundant equality rows | Row removal | 2 |
| Zero right-hand side | Degeneracy | 0 |
| `x ≤ 1` and `x ≥ 2` | **Infeasibility** | Phase I minimum of exactly 1 |
| `min −x − y`, `x − y ≤ 1` | **Unboundedness** | Detected |
| Beale-style example | Heavy degeneracy | −1.25 |
| Hand examples E1–E10 from Layer 1 | NorthStar structure | All 11 match, including E5's infeasibility |

**The cycling example:** it's solved correctly and has degenerate pivots, and the anti-cycling rule is in place. But this test doesn't prove the plain rule would have cycled here without it, because that wasn't run.

**On a NorthStar instance:** an automated test confirms decision variables and every row's dual match HiGHS on the small instance.

## 5. The benchmark

### Instances

| Instance | Contents |
|---|---|
| **Small** | P1, D2, Dallas, Milwaukee, Food, 6 days. Includes a 2-day lane and every constraint type. Sizing follows the full model's rules applied to this smaller demand (assumption X2) |
| **Medium** | Full network, both families, first 7 days |
| **Complete** | The full 21-day base LP. It's an extra stress test, beyond the small instance the task asked for |

All solvers get the same matrices, read from the Pyomo model.

### Comparison

| Measure | Small | Medium | Complete |
|---|---|---|---|
| Objective: all solvers | 65,005.6155 | 172,009.3941 | 534,614.3314 |
| Largest objective difference from Python | 5.1e-11 | 3.5e-10 | 1.2e-10 |
| Largest decision-variable difference | 2.3e-12 | 4.5e-12 | 9.1e-13 |
| Decision variables that differ | 0 | 0 | 0 |
| Largest primal violation, Python | 1.1e-12 | 6.8e-13 | 9.1e-13 |
| Lowest reduced cost, Python | −8.9e-16 | −3.1e-15 | −2.7e-15 |
| Primal-dual gap, Python | 7.3e-12 | 5.8e-11 | 1.2e-10 |

### Iterations

| | Small | Medium | Complete |
|---|---:|---:|---:|
| Python Phase I | 29 | 172 | 470 |
| Python Phase II | 14 | 97 | 309 |
| Degenerate pivots | 12 | 80 | 240 |
| Pivots under Bland's rule | 0 | 0 | 4 |
| MATLAB total, Bland's rule throughout | 42 | 739 | Not run |

**What the small instance's log shows:** about 28% of its pivots are degenerate, mostly in Phase I. Phase II ends with `stock[M5,F1,4]` entering at a reduced cost of −0.0147, for a final cost of 65,005.6155. Capacity binds on day 3, with a shadow price of 252.32 CU per line hour.

**Dantzig vs. Bland:** on the medium instance, Bland's rule took 739 pivots against 269 for Dantzig's rule, nearly 3 times as many. Those come from different codes, but they use the same maths.

### Computational time

| Instance | Python ÷ HiGHS simplex |
|---|---:|
| Small | About 1.3 × |
| Medium | About 34 × |
| Complete | About 570 × |

**HiGHS is far faster as size grows.** It uses sparse matrices and updates its factorization, while this code is dense and refactorizes every iteration. On the small instance, the times are too close to rank reliably.

**How to read these times:**
- Python and HiGHS are medians of 5 runs, except the complete LP, which was run once for Python.
- MATLAB is a single run, excluding its start-up of about 30 seconds.
- HiGHS's time includes passing the model from Pyomo.
- MATLAB's times reflect its different pivoting rule, so they don't compare the languages.

## 6. About the MATLAB check

**The Optimization Toolbox isn't installed, so `linprog` isn't available.** MATLAB R2026a runs here and reports a licence for the toolbox, but the toolbox itself is missing.

So the benchmark uses a separate two-phase revised simplex written in MATLAB, with an independent optimality check there.

| What it is | What it isn't |
|---|---|
| A different codebase in a different language, with its own linear algebra | Code from a different author: the same author wrote both |
| A different pivoting path | A commercial solver |
| An independent recalculation of feasibility, duality and slackness | A check of the shared theory: an error in my understanding could appear in both |

HiGHS is the truly independent solver here, and it agrees.

**If you install the toolbox,** the script will use `linprog` automatically. That path hasn't been tested, because it can't run on this machine.

## 7. Limits of this implementation

- **Not suited to large models.** The complete LP takes about 65 seconds, against 0.11 for HiGHS, and it would scale badly beyond that.
- **Variables have no upper bounds or special handling.** Bounds must be written as rows, which makes the LP bigger.
- **No scaling or presolve.** Badly scaled data could cause trouble that didn't appear here.
- **No MILP.** Layers 4–5 use HiGHS, as you instructed.
- **Tolerances are judgement calls.** They weren't sensitivity-tested (assumption X3).
- **Cycling isn't fully ruled out by testing.** Bland's rule prevents it in theory, but the tests don't show that the code would otherwise cycle.
