"""Backward dynamic programming for one distribution centre and one product family (the deck's Layer 9).

    State       I_t   stock at the start of day t, on a grid 0, delta, ..., I_max (I_max = storage)
    Decision    x_t   cases ordered (arrive at once), 0 <= x_t <= Q_max (dock), I_t + x_t <= I_max
                      equivalently the order-up-to level y_t = I_t + x_t
    Demand      D_t   a discrete random variable (or a known number, deterministic case)
    Transition  I_{t+1} = (y_t - D_t)^+                     unmet demand is lost (as in every NorthStar layer)
    Cost        K 1[x_t > 0] + c x_t + E[ h (y_t - D_t)^+ + pi (D_t - y_t)^+ ]
    Bellman     V_t(I) = min_{x} { K 1[x > 0] + c x + E[ h (I+x-D)^+ + pi (D-I-x)^+ + V_{t+1}((I+x-D)^+) ] }
    Terminal    V_{T+1}(I) = 0   (stock left after the horizon has no value, as in the deck's DP)

Computed with G_t(y) = c y + E[ h (y-D)^+ + pi (D-y)^+ + V_{t+1}((y-D)^+) ], so that
    no order:  V_t(I) = G_t(I) - c I
    order:     V_t(I) = K - c I + min over y in (I, I + Q_max] of G_t(y)
"""
from dataclasses import dataclass

import numpy as np


@dataclass
class NodeProblem:
    K: float  # fixed cost per order
    c: float  # cost per case ordered
    h: float  # holding cost per case left at the end of a day
    pi: float  # cost per case of lost demand
    delta: float  # grid step, cases
    i_max: float  # storage limit (top of the grid)
    q_max: float  # most that can be ordered in a day
    i0: float  # opening stock
    demand: list  # per day: list of (cases, probability); one pair = deterministic


@dataclass
class DPResult:
    V: np.ndarray  # V[t, i]: optimal expected cost from day t with stock grid[i]; t = 0 .. T (row T is terminal)
    order_up_to: np.ndarray  # y*[t, i], cases
    grid: np.ndarray
    expected_cost: float  # V at day 1, opening stock


def _grid(p):
    n = int(round(p.i_max / p.delta))
    return np.arange(n + 1) * p.delta


def solve(p):
    grid = _grid(p)
    n, T = len(grid), len(p.demand)
    qn = int(round(p.q_max / p.delta))
    V = np.zeros((T + 1, n))
    Y = np.zeros((T, n))
    for t in range(T - 1, -1, -1):
        # G(y) for every order-up-to level y on the grid.
        G = p.c * grid.copy()
        for d, prob in p.demand[t]:
            left = np.maximum(grid - d, 0.0)
            short = np.maximum(d - grid, 0.0)
            nxt = np.minimum(np.rint(left / p.delta).astype(int), n - 1)
            G += prob * (p.h * left + p.pi * short + V[t + 1, nxt])
        best = np.empty(n)
        arg = np.empty(n, dtype=int)
        for i in range(n):
            stay = G[i] - p.c * grid[i]
            hi = min(n - 1, i + qn)
            if hi > i:
                j = i + 1 + int(np.argmin(G[i + 1: hi + 1]))
                order = p.K + G[j] - p.c * grid[i]
            else:
                j, order = i, np.inf
            if order < stay - 1e-9:
                best[i], arg[i] = order, j
            else:
                best[i], arg[i] = stay, i
        V[t] = best
        Y[t] = grid[arg]
    i0 = int(round(p.i0 / p.delta))
    return DPResult(V, Y, grid, float(V[0, i0]))


def policy_structure(result, p, tol=1e-6):
    """Is each day's policy (s, S)? Order exactly when stock < s, then up to S (or as far as the order limit allows).

    Returns one row per day: s, S, whether the ordering region is {I < s}, and how many stock levels break the rule.
    """
    rows = []
    grid = result.grid
    for t in range(result.order_up_to.shape[0]):
        y = result.order_up_to[t]
        orders = y > grid + tol
        if not orders.any():
            rows.append({"day": t + 1, "s": 0.0, "S": None, "orders": 0, "contiguous_from_zero": True, "violations": 0, "capacity_capped": 0})
            continue
        s = float(grid[orders].max() + p.delta)  # reorder point: the first stock level that doesn't order
        S = float(np.max(y[orders]))
        contiguous = bool(orders[: int(round(s / p.delta))].all())
        target = np.minimum(S, grid + p.q_max)  # order up to S, or as far as the limit allows
        bad = int(np.sum(orders & (np.abs(y - target) > tol))) + int(np.sum(~orders[: int(round(s / p.delta))]))
        capped = int(np.sum(orders & (grid + p.q_max < S - tol)))
        rows.append({"day": t + 1, "s": s, "S": S, "orders": int(orders.sum()), "contiguous_from_zero": contiguous, "violations": bad, "capacity_capped": capped})
    return rows


def evaluate_plan(p, orders):
    """Exact expected cost of a FIXED order plan (orders[t] cases on day t, whatever the stock), demand as in p.

    Tracks the probability of every stock level day by day. Orders are clipped to storage."""
    grid = _grid(p)
    n = len(grid)
    dist = np.zeros(n)
    dist[int(round(p.i0 / p.delta))] = 1.0
    total = 0.0
    for t, x in enumerate(orders):
        new = np.zeros(n)
        for i in np.nonzero(dist > 0)[0]:
            y = min(grid[i] + x, grid[-1])
            cost = (p.K if x > 1e-9 else 0.0) + p.c * (y - grid[i])
            for d, prob in p.demand[t]:
                left, short = max(y - d, 0.0), max(d - y, 0.0)
                total += dist[i] * prob * (cost + p.h * left + p.pi * short)
                new[min(int(round(left / p.delta)), n - 1)] += dist[i] * prob
        dist = new
    return total


def simulate(p, result, paths):
    """Cost of the DP policy along given demand paths (each a list of daily demand). Returns per-path costs."""
    out = []
    for path in paths:
        i, total = p.i0, 0.0
        for t, d in enumerate(path):
            k = int(round(i / p.delta))
            y = float(result.order_up_to[t, k])
            total += (p.K if y > i + 1e-9 else 0.0) + p.c * (y - i) + p.h * max(y - d, 0.0) + p.pi * max(d - y, 0.0)
            i = round(max(y - d, 0.0) / p.delta) * p.delta
        out.append(total)
    return out


def simulate_plan(p, orders, paths):
    """Cost of a fixed order plan along given demand paths."""
    out = []
    for path in paths:
        i, total = p.i0, 0.0
        for t, d in enumerate(path):
            y = min(i + orders[t], p.i_max)
            total += (p.K if orders[t] > 1e-9 else 0.0) + p.c * (y - i) + p.h * max(y - d, 0.0) + p.pi * max(d - y, 0.0)
            i = round(max(y - d, 0.0) / p.delta) * p.delta
        out.append(total)
    return out
