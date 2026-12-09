"""Duals of the Layer 1 LP. Derivation is in docs/duality.md, sections 1-3.

Sign convention, used everywhere in this project:
    lam  = dZ*/d(requirement at a balance row): the value of one more case at a place and day
    mu, nu, delta, psi, xi, phi >= 0 price a limit, so dZ*/d(limit) = -price
    eps >= 0 prices a minimum, so dZ*/d(minimum) = +eps

HiGHS reports dZ*/d(right-hand side) for rows as Pyomo arranged them. extract_duals()
converts those into the convention above. The conversion is then tested against the
hand-derived dual constraints, so a wrong sign fails loudly instead of misleading.
"""
from dataclasses import dataclass

import pyomo.environ as pyo
from pyomo.contrib.appsi.solvers import Highs
from pyomo.repn import generate_standard_repn

from . import model as primal

TOL = 1e-6


@dataclass
class SolvedLP:
    model: object
    solver: object
    objective: float
    status: str

    @property
    def highs(self):
        return self.solver._solver_model

    def row(self, constraint):
        return self.solver._pyomo_con_to_solver_con_map[constraint]


def solve_primal(inst):
    m = primal.build_model(inst)
    opt = Highs()
    opt.highs_options = {"solver": "simplex", "output_flag": False}
    opt.config.load_solution = False
    result = opt.solve(m)
    status = str(result.termination_condition).rsplit(".", 1)[-1]
    if status != "optimal":
        return SolvedLP(m, opt, None, status)
    result.solution_loader.load_vars()
    return SolvedLP(m, opt, float(result.best_feasible_objective), status)


def _coef(constraint, var):
    repn = generate_standard_repn(constraint.body)
    for v, c in zip(repn.linear_vars, repn.linear_coefs):
        if v is var:
            return c
    raise KeyError(var.name)


def dock_keys(inst):
    """Dock rows exist only where a shipment variable can arrive."""
    if not inst.options.dock:
        return []
    keys = []
    for n in [*inst.dcs, *inst.markets]:
        for t in inst.periods:
            if any(t - inst.lanes[a].lead_time >= 1 for a in inst.inbound(n)):
                keys.append((n, t))
    return keys


def ending_keys(inst):
    if not inst.options.ending_stock:
        return []
    return [(n, f) for n in inst.stock_nodes for f in inst.families if inst.ending_stock.get((n, f), 0.0) > 0]


def extract_duals(lp, inst):
    """Read HiGHS duals and convert them to the project's sign convention."""
    m = lp.model
    raw = lp.solver.get_duals()
    F, T = inst.families, inst.periods
    lam = {}
    for p in inst.plants:
        for f in F:
            for t in T:
                c = m.plant_balance[p, f, t]
                lam[p, f, t] = _coef(c, m.make[p, f, t]) * raw[c]  # my row has +1 on make
    for d in inst.dcs:
        for f in F:
            for t in T:
                c = m.dc_balance[d, f, t]
                lam[d, f, t] = -_coef(c, m.stock[d, f, t]) * raw[c]  # my row has -1 on stock
    for k in inst.markets:
        for f in F:
            for t in T:
                c = m.market_balance[k, f, t]
                lam[k, f, t] = _coef(c, m.short[k, f, t]) * raw[c]  # my row has +1 on lost sales

    def upper(block, keys):
        return {key: -raw[block[key]] for key in keys}

    duals = {
        "lam": lam,
        "xi": upper(m.short_limit, [(k, f, t) for k in inst.markets for f in F for t in T]),
        "mu": upper(m.capacity, [(p, t) for p in inst.plants for t in T]),
        "psi": upper(m.overtime_cap, [(p, t) for p in inst.plants for t in T]) if inst.options.overtime else {},
        "nu": upper(m.storage_limit, [(n, t) for n in inst.stock_nodes for t in T]),
        "delta": upper(m.dock_limit, dock_keys(inst)) if inst.options.dock else {},
        "phi": upper(m.fill_rate, inst.markets),
        "eps": {key: raw[m.ending_stock[key]] for key in ending_keys(inst)} if inst.options.ending_stock else {},
    }
    return duals


def right_hand_sides(inst):
    """Right-hand side of each balance row in the dual derivation's form."""
    b = {}
    for n in [*inst.plants, *inst.dcs, *inst.markets]:
        for f in inst.families:
            for t in inst.periods:
                value = inst.demand[n, f, t] if n in inst.markets else 0.0
                if t == 1 and n in inst.stock_nodes:
                    value -= inst.initial_inventory[n, f]
                for a in inst.inbound(n):
                    value -= inst.initial_pipeline.get((a, f, t), 0.0)
                b[n, f, t] = value
    return b


def dock_limit(inst, n, t):
    pipeline = sum(c for (a, f, d), c in inst.initial_pipeline.items() if d == t and inst.lanes[a].dest == n)
    return inst.dock[n] - pipeline


def dual_objective(inst, d):
    """Works on numbers or Pyomo variables, so one formula serves both uses."""
    F, T = inst.families, inst.periods
    b = right_hand_sides(inst)
    total = sum(b[key] * d["lam"][key] for key in b)
    total -= sum(inst.demand[key] * d["xi"][key] for key in d["xi"])
    total -= sum(inst.line_hours[p] * d["mu"][p, t] for p, t in d["mu"])
    total -= sum(inst.overtime_cap[p] * d["psi"][p, t] for p, t in d["psi"])
    total -= sum(inst.storage[n] * d["nu"][n, t] for n, t in d["nu"])
    total -= sum(dock_limit(inst, n, t) * d["delta"][n, t] for n, t in d["delta"])
    total -= sum((1 - inst.fill_rate[k]) * sum(inst.demand[k, f, t] for f in F for t in T) * d["phi"][k] for k in d["phi"])
    total += sum(inst.ending_stock[key] * d["eps"][key] for key in d["eps"])
    return total


def reduced_costs(inst, d):
    """One entry per primal variable: cost minus the dual value it earns. Must be >= 0."""
    F, T = inst.families, inst.periods
    last = T[-1]
    rc = {}
    for p in inst.plants:
        for f in F:
            for t in T:
                rc["make", p, f, t] = inst.unit_cost[p, f] - (d["lam"][p, f, t] - inst.hours_per_case[p, f] * d["mu"][p, t])
    for a, lane in inst.lanes.items():
        for f in F:
            for t in T:
                if inst.can_ship(a, t):
                    arrive = t + lane.lead_time
                    dock = d["delta"].get((lane.dest, arrive), 0.0)
                    rc["ship", a, f, t] = lane.unit_cost - (d["lam"][lane.dest, f, arrive] - dock - d["lam"][lane.origin, f, t])
    for n in inst.stock_nodes:
        for f in F:
            for t in T:
                if t < last:
                    rc["stock", n, f, t] = inst.holding_cost[n, f] - (d["lam"][n, f, t + 1] - d["lam"][n, f, t] - d["nu"][n, t])
                else:
                    rc["stock", n, f, t] = inst.holding_cost[n, f] - (d["eps"].get((n, f), 0.0) - d["lam"][n, f, t] - d["nu"][n, t])
    for k in inst.markets:
        for f in F:
            for t in T:
                rc["short", k, f, t] = inst.shortage_penalty[k, f] - (d["lam"][k, f, t] - d["xi"][k, f, t] - d["phi"][k])
    if inst.options.overtime:
        for p in inst.plants:
            for t in T:
                rc["overtime", p, t] = inst.overtime_cost[p] - (d["mu"][p, t] - d["psi"][p, t])
    return rc


def build_dual_model(inst):
    """The hand-derived dual as its own LP. It shares nothing with the primal model."""
    m = pyo.ConcreteModel(name="NorthStar_Layer1_Dual")
    F, T = inst.families, inst.periods
    nodes = [*inst.plants, *inst.dcs, *inst.markets]
    m.lam = pyo.Var(nodes, F, T, domain=pyo.Reals)
    m.xi = pyo.Var(inst.markets, F, T, domain=pyo.NonNegativeReals)
    m.mu = pyo.Var(inst.plants, T, domain=pyo.NonNegativeReals)
    m.nu = pyo.Var(inst.stock_nodes, T, domain=pyo.NonNegativeReals)
    m.phi = pyo.Var(inst.markets, domain=pyo.NonNegativeReals)
    d = {
        "lam": {k: m.lam[k] for k in m.lam},
        "xi": {k: m.xi[k] for k in m.xi},
        "mu": {k: m.mu[k] for k in m.mu},
        "nu": {k: m.nu[k] for k in m.nu},
        "phi": {k: m.phi[k] for k in m.phi},
        "psi": {},
        "delta": {},
        "eps": {},
    }
    if inst.options.overtime:
        m.psi = pyo.Var(inst.plants, T, domain=pyo.NonNegativeReals)
        d["psi"] = {k: m.psi[k] for k in m.psi}
    if inst.options.dock:
        m.delta = pyo.Var(dock_keys(inst), domain=pyo.NonNegativeReals)
        d["delta"] = {k: m.delta[k] for k in m.delta}
    if inst.options.ending_stock:
        m.eps = pyo.Var(ending_keys(inst), domain=pyo.NonNegativeReals)
        d["eps"] = {k: m.eps[k] for k in m.eps}
    rc = reduced_costs(inst, d)
    keys = list(rc)  # primal variables have different numbers of indices, so number the rows
    m.dual_feasibility = pyo.Constraint(range(len(keys)), rule=lambda m, i: rc[keys[i]] >= 0)
    m.objective = pyo.Objective(expr=dual_objective(inst, d), sense=pyo.maximize)
    return m


def solve_dual(inst):
    """Solve the dual LP by itself. Returns its status and optimal value."""
    m = build_dual_model(inst)
    opt = pyo.SolverFactory("appsi_highs")
    opt.highs_options = {"solver": "simplex", "output_flag": False}
    result = opt.solve(m, load_solutions=False)
    status = str(result.solver.termination_condition)
    if not pyo.check_optimal_termination(result):
        return status, None, m
    m.solutions.load_from(result)
    return status, float(pyo.value(m.objective)), m


def dual_values(m):
    """Numbers from a solved dual model, in the same form as extract_duals."""
    out = {}
    for name in ("lam", "xi", "mu", "psi", "nu", "delta", "phi", "eps"):
        block = getattr(m, name, None)
        out[name] = {k: pyo.value(block[k]) for k in block} if block is not None else {}
    return out


def primal_values(lp):
    m = lp.model
    values = {}
    for name in ("make", "ship", "stock", "short", "overtime"):
        block = getattr(m, name, None)
        if block is None:
            continue
        for key in block:
            full = key if isinstance(key, tuple) else (key,)
            values[(name, *full)] = pyo.value(block[key])
    return values


def slacks(inst, x):
    """Spare room in every inequality, recalculated from the primal values."""
    F, T = inst.families, inst.periods

    def arrivals(n, f, t):
        total = sum(x.get(("ship", a, f, t - inst.lanes[a].lead_time), 0.0) for a in inst.inbound(n))
        return total + sum(inst.initial_pipeline.get((a, f, t), 0.0) for a in inst.inbound(n))

    s = {"xi": {}, "mu": {}, "psi": {}, "nu": {}, "delta": {}, "phi": {}, "eps": {}}
    for k in inst.markets:
        for f in F:
            for t in T:
                s["xi"][k, f, t] = inst.demand[k, f, t] - x["short", k, f, t]
        total = sum(inst.demand[k, f, t] for f in F for t in T)
        s["phi"][k] = (1 - inst.fill_rate[k]) * total - sum(x["short", k, f, t] for f in F for t in T)
    for p in inst.plants:
        for t in T:
            over = x.get(("overtime", p, t), 0.0)
            s["mu"][p, t] = inst.line_hours[p] + over - sum(inst.hours_per_case[p, f] * x["make", p, f, t] for f in F)
            if inst.options.overtime:
                s["psi"][p, t] = inst.overtime_cap[p] - over
    for n in inst.stock_nodes:
        for t in T:
            s["nu"][n, t] = inst.storage[n] - sum(x["stock", n, f, t] for f in F)
    for n, t in dock_keys(inst):
        s["delta"][n, t] = inst.dock[n] - sum(arrivals(n, f, t) for f in F)
    for n, f in ending_keys(inst):
        s["eps"][n, f] = x["stock", n, f, T[-1]] - inst.ending_stock[n, f]
    return s


def verify(inst, lp, d, tolerance=1e-5):
    """Strong duality, dual feasibility and complementary slackness. Returns (name, passed, detail)."""
    x = primal_values(lp)
    rc = reduced_costs(inst, d)
    s = slacks(inst, x)
    checks = []

    def add(name, passed, detail):
        checks.append((name, bool(passed), detail))

    status, dual_z, _ = solve_dual(inst)
    z = lp.objective
    formula = dual_objective(inst, d)
    add("Strong duality: separate dual LP equals primal", dual_z is not None and abs(dual_z - z) <= tolerance * max(1.0, abs(z)), f"primal {z:,.4f}, dual LP {dual_z if dual_z is None else format(dual_z, ',.4f')} ({status})")
    add("Strong duality: HiGHS duals in the hand-derived objective", abs(formula - z) <= tolerance * max(1.0, abs(z)), f"primal {z:,.4f}, dual objective {formula:,.4f}")
    worst = min(rc.values())
    add("Dual feasibility: no reduced cost is negative", worst >= -tolerance, f"lowest {worst:.2e}")
    for name in ("xi", "mu", "psi", "nu", "delta", "phi", "eps"):
        if d[name]:
            add(f"Dual sign: {name} is not negative", min(d[name].values()) >= -tolerance, f"lowest {min(d[name].values()):.2e}")
    gap = max(abs(x[key] * value) for key, value in rc.items())
    add("Complementary slackness: variable x reduced cost = 0", gap <= tolerance * 100, f"largest {gap:.2e}")
    gap = 0.0
    for name, values in s.items():
        for key, slack in values.items():
            gap = max(gap, abs(slack * d[name][key]))
    add("Complementary slackness: price x slack = 0", gap <= tolerance * 100, f"largest {gap:.2e}")
    return checks, {"primal": z, "dual_lp": dual_z, "dual_formula": formula}


def degeneracy(lp, d, inst, x=None, tolerance=1e-7):
    """How unique is this solution? Counts from the final simplex basis."""
    import highspy

    h = lp.highs
    basis = h.getBasis()
    solution = h.getSolution()
    basic_cols = [i for i, st in enumerate(basis.col_status) if st == highspy.HighsBasisStatus.kBasic]
    basic_zero = sum(abs(solution.col_value[i]) <= tolerance for i in basic_cols)
    nonbasic = [i for i, st in enumerate(basis.col_status) if st != highspy.HighsBasisStatus.kBasic]
    zero_rc = sum(abs(solution.col_dual[i]) <= tolerance for i in nonbasic)
    return {
        "basic variables": len(basic_cols),
        "basic variables at zero (primal degeneracy)": int(basic_zero),
        "non-basic variables": len(nonbasic),
        "non-basic with zero reduced cost (alternative plans may exist)": int(zero_rc),
    }


def row_slope(lp, row, step):
    """dZ*/d(row limit) measured by re-solving with the limit moved. Restores the row afterwards."""
    h = lp.highs
    lp_data = h.getLp()
    lower, upper = lp_data.row_lower_[row], lp_data.row_upper_[row]
    base = h.getInfo().objective_function_value
    slopes = []
    for delta in (step, -step):
        new_lower = lower + delta if lower > -1e30 else lower
        new_upper = upper + delta if upper < 1e30 else upper
        h.changeRowBounds(row, new_lower, new_upper)
        h.run()
        if h.getModelStatus().name != "kOptimal":
            slopes.append(None)
        else:
            slopes.append((h.getInfo().objective_function_value - base) / delta)
    h.changeRowBounds(row, lower, upper)
    h.run()
    return slopes[1], slopes[0]  # left slope, right slope
