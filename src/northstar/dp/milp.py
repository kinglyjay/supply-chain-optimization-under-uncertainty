"""The same single-node problem as a MILP (deterministic demand), for the DP comparison.

    min  sum_t  K z_t + c x_t + h I_t + pi u_t
    s.t. I_t = I_{t-1} + x_t - d_t + u_t      (u_t: lost demand; I_0 = opening stock)
         x_t <= Q_max z_t,  I_{t-1} + x_t <= I_max,  u_t <= d_t,  z_t in {0,1},  x, I, u >= 0
Identical assumptions to the DP: same costs, no lead time, lost sales, storage and order limits, no value
after the horizon. With demand on the DP's grid, both give the same optimum (lot sizing with fixed setups is
a network flow, so an optimum exists on the grid).
"""
import pyomo.environ as pyo

from northstar.milp import solver


def build(p, demand):
    T = range(len(demand))
    m = pyo.ConcreteModel()
    m.x = pyo.Var(T, domain=pyo.NonNegativeReals)
    m.z = pyo.Var(T, domain=pyo.Binary)
    m.I = pyo.Var(T, domain=pyo.NonNegativeReals)
    m.u = pyo.Var(T, domain=pyo.NonNegativeReals)
    prev = lambda t: p.i0 if t == 0 else m.I[t - 1]
    m.balance = pyo.Constraint(T, rule=lambda m, t: m.I[t] == prev(t) + m.x[t] - demand[t] + m.u[t])
    m.order_limit = pyo.Constraint(T, rule=lambda m, t: m.x[t] <= p.q_max * m.z[t])
    m.storage = pyo.Constraint(T, rule=lambda m, t: prev(t) + m.x[t] <= p.i_max)
    m.lost_limit = pyo.Constraint(T, rule=lambda m, t: m.u[t] <= demand[t])
    m.total_cost = pyo.Objective(expr=sum(p.K * m.z[t] + p.c * m.x[t] + p.h * m.I[t] + p.pi * m.u[t] for t in T), sense=pyo.minimize)
    return m


def solve(p, demand, engine="highs"):
    m = build(p, demand)
    r = solver.solve(m, 300, 1e-9, engine=engine)
    orders = [float(pyo.value(m.x[t])) for t in m.x]
    return r, orders, m
