"""Validation module: check every scenario's plan with separate arithmetic, never the model's equations.

Per scenario, the Layer 5 checks run unchanged where they still apply: network balances, demand split,
line-state walk, capacity, workforce and labor hours. Replaced or added:
    trucks        booked trips are whole; trips = booked + extra; loads fit the trips; booked trucks on
                  the road fit the fleet; extra trips fit the premium trucks hired; premium within limit
    outages       on an outage day, production and changeover hours fit the reduced hours plus reduced
                  overtime
    fill rate     soft (A1): the shortfall below 95% is recomputed from lost sales and priced
    cost          every part recomputed and the scenario total rebuilt
Across scenarios:
    nonanticipativity   stage-1 decisions identical in every scenario (SP, EEV)
    expectation         the reported expected cost = sum of probability x scenario cost
"""
import math
from types import SimpleNamespace

import pyomo.environ as pyo

from northstar.integrated import results as int_results
from northstar.integrated import validation as int_validation
from northstar.lp.validation import Check

from . import model as sm
from . import scenarios as sc

TOL = 1e-5
REPLACED = {
    "every market meets its fill-rate target",  # soft in Layer 6 (A1), checked below
    "total = network costs + changeovers + labor + trips + premium trucks + shift tie-break",  # rebuilt below with the fill penalty
}


def plan_values(m):
    """Plain values of the decisions this module checks, read once from a solved block."""
    raw = lambda var: {k: float(pyo.value(var[k])) for k in var}
    return {name: raw(getattr(m, name)) for name in ("booked", "extra_trips", "trips", "extra_trucks", "fill_shortfall")} | {
        "cost_fill": float(pyo.value(m.cost_fill)), "cost_total": float(pyo.value(m.cost_total))}


def extract(m, inst):
    """The scenario's plan as Layer 5 tables, so Layer 5's independent checks can run on it."""
    network = float(pyo.value(m.cost_total)) - float(pyo.value(m.cost_fill))
    report = SimpleNamespace(objective=network, status="optimal", bound=None, gap=None, nodes=None, seconds=0.0, is_optimal=True, has_solution=True)
    return int_results.extract(m, inst, report)


def validate_scenario(inst, setup, res, scenario, m, settings, tolerance=TOL):
    """inst: the base instance; the scenario's demand and outage are applied here, independently of the model."""
    si = sc.scenario_instance(inst, scenario)
    sol = extract(m, si)
    v = plan_values(m)
    checks = [c for c in int_validation.validate(si, setup, res, sol, workforce=True, trucks=False, tolerance=tolerance, require_proof=False) if c.name not in REPLACED]
    add = lambda group, name, passed, detail="": checks.append(Check(group, name, bool(passed), str(detail)))
    T, F, P = inst.periods, inst.families, inst.plants
    base = sol.milp.base

    # Trucks.
    whole = max((abs(x - round(x)) for x in v["booked"].values()), default=0.0)
    add("Trucks", "booked regular trips are whole numbers", whole <= tolerance, f"largest distance {whole:.2e}")
    split = max((abs(v["trips"][k] - v["booked"][k] - v["extra_trips"][k]) for k in v["trips"]), default=0.0)
    add("Trucks", "trips sent = booked trips + extra trips, every lane and day", split <= tolerance, f"largest gap {split:.2e}")
    low = min([*v["extra_trips"].values(), *v["extra_trucks"].values(), 0.0])
    add("Trucks", "extra trips and premium trucks are not negative", low >= -tolerance, f"lowest {low:.2e}")
    load = base.shipments.groupby(["lane_id", "ship_day"])["cases"].sum()
    over = max((load.get(k, 0.0) - res.truck_capacity * n for k, n in v["trips"].items()), default=0.0)
    stray = [k for k, c in load.items() if c > tolerance and k not in v["trips"]]
    add("Trucks", "every lane-day's load fits in the trips sent", over <= tolerance * 100 and not stray, f"largest excess {over:.2e} cases")
    road = lambda d, t: sum(n for (a, j), n in d.items() if j <= t <= j + 2 * inst.lanes[a].lead_time - 1)
    worst_fleet = max(road(v["booked"], t) - res.fleet_size for t in T)
    add("Trucks", "booked trucks on the road each day fit in the fleet", worst_fleet <= tolerance, f"largest excess {worst_fleet:.2e}")
    worst_prem = max(road(v["extra_trips"], t) - v["extra_trucks"][t] for t in T)
    add("Trucks", "extra trips each day fit in the premium trucks hired", worst_prem <= tolerance, f"largest excess {worst_prem:.2e}")
    add("Trucks", "premium trucks within the daily limit", max(v["extra_trucks"].values()) <= res.max_extra + tolerance)
    trips_cost = sum(res.trip_cost[a] * n for (a, t), n in v["trips"].items())
    premium = res.premium_cost * sum(v["extra_trucks"].values())
    add("Objective", "trip cost matches a recalculation", abs(trips_cost - sol.costs["trips"]) <= 1e-3, f"reported {sol.costs['trips']:,.4f}, recalculated {trips_cost:,.4f}")
    add("Objective", "premium truck cost matches a recalculation", abs(premium - sol.costs["premium"]) <= 1e-3, f"reported {sol.costs['premium']:,.4f}, recalculated {premium:,.4f}")

    # Outages.
    frac = scenario.capacity_fraction(P, T)
    make = {(r.node_id, r.product_id, r.day): r.cases for r in base.production.itertuples()}
    ot = {(r.node_id, r.day): r.hours for r in base.overtime.itertuples()}
    moves = sol.milp.moves
    worst_h = worst_o = 0.0
    for p in P:
        for t in T:
            if frac[p, t] >= 1.0:
                continue
            hours = sum(inst.hours_per_case[p, f] * make[p, f, t] for f in F) + sum(setup.changeover_hours[p, f, g] * round(moves[p, f, g, t]) for f in F for g in F if f != g)
            worst_h = max(worst_h, hours - frac[p, t] * inst.line_hours[p] - ot.get((p, t), 0.0))
            worst_o = max(worst_o, ot.get((p, t), 0.0) - frac[p, t] * inst.overtime_cap.get(p, 0.0))
    outage = scenario.outage
    add("Outages", "production and changeovers fit the reduced hours on outage days", worst_h <= tolerance, f"largest excess {worst_h:.2e} hours" + (f"; outage at {outage.plant}, days {outage.start}-{outage.end}" if outage else "; no outage"))
    add("Outages", "overtime fits the reduced cap on outage days", worst_o <= tolerance, f"largest excess {worst_o:.2e} hours")

    # Soft fill rate (A1).
    short = {(r.node_id, r.product_id, r.day): r.shortage for r in base.shortages.itertuples()}
    price = sm.market_price(si)
    needed, worst_short = 0.0, 0.0
    for k in inst.markets:
        lost = sum(short.get((k, f, t), 0.0) for f in F for t in T)
        total = sum(si.demand[k, f, t] for f in F for t in T)
        gap = max(0.0, lost - (1 - inst.fill_rate[k]) * total)
        needed += settings["fill_penalty_price_multiple"] * price[k] * gap
        worst_short = max(worst_short, gap - v["fill_shortfall"][k])
    add("Fill rate", "every shortfall below the 95% target is counted", worst_short <= tolerance, f"largest uncounted {worst_short:.2e} cases")
    add("Objective", "95% shortfall penalty matches a recalculation from lost sales", abs(needed - v["cost_fill"]) <= 1e-3, f"reported {v['cost_fill']:,.4f}, recalculated {needed:,.4f}")

    labor = sum(res.regular_rate[p] * res.shift_hours[p, k] * round(x) for (p, k, t), x in sol.workers.items())
    total = base.objective + sol.milp.block_cost + labor + trips_cost + premium + sol.costs.get("shift_tiebreak", 0.0) + needed
    add("Objective", "scenario total = network + changeovers + labor + trips + premium + tie-break + 95% penalty", abs(total - v["cost_total"]) <= max(1e-3, 1e-7 * abs(total)), f"reported {v['cost_total']:,.4f}, rebuilt {total:,.4f}")
    return checks


def validate_problem(inst, setup, res, scenarios, problem, settings, shared_stage1=True):
    """All scenario checks plus the cross-scenario ones. Returns [(scenario id, Check)]."""
    out = []
    for scen in scenarios:
        for c in validate_scenario(inst, setup, res, scen, problem.runs[scen.id].model, settings):
            out.append((scen.id, c))
    add = lambda name, passed, detail="": out.append(("all", Check("Stochastic structure", name, bool(passed), str(detail))))
    probs = sum(s.probability for s in scenarios)
    add("scenario probabilities sum to 1", abs(probs - 1.0) <= 1e-9, f"sum {probs:.12f}")
    costs = {s.id: float(pyo.value(problem.runs[s.id].model.cost_total)) for s in scenarios}
    expected = sum(s.probability * costs[s.id] for s in scenarios)
    add("expected cost = sum of probability x scenario cost", abs(expected - problem.expected) <= max(1e-3, 1e-7 * abs(expected)), f"reported {problem.expected:,.4f}, recalculated {expected:,.4f}")
    if shared_stage1:
        worst, name_worst = 0.0, ""
        first = sm.stage1_values(problem.runs[scenarios[0].id].model)
        for s in scenarios[1:]:
            vals = sm.stage1_values(problem.runs[s.id].model)
            for name in sm.STAGE1:
                d = max((abs(vals[name][i] - first[name][i]) for i in first[name]), default=0)
                if d > worst:
                    worst, name_worst = d, name
        add("nonanticipativity: stage-1 decisions are identical in every scenario", worst == 0, f"largest difference {worst} ({name_worst or 'none'})")
        if problem.stage1 is not None:
            diff = max((abs(first[n][i] - problem.stage1[n][i]) for n in sm.STAGE1 for i in first[n]), default=0)
            add("every scenario uses the reported stage-1 plan", diff == 0, f"largest difference {diff}")
    return out


def ordering_checks(vals, tolerance=1e-6):
    """WS <= SP <= EEV, within the proven ranges (Week 10 milestone)."""
    add = lambda name, passed, detail: Check("Stochastic structure", name, bool(passed), detail)
    return [
        add("WS <= SP (perfect information can't cost more)", vals["WS lower bound"] <= vals["SP"] + tolerance, f"WS {vals['WS']:,.2f} (bound {vals['WS lower bound']:,.2f}), SP {vals['SP']:,.2f}"),
        add("SP <= EEV (the stochastic plan is never worse than the EV plan)", vals["SP"] <= vals["EEV"] + tolerance, f"SP {vals['SP']:,.2f}, EEV {vals['EEV']:,.2f}"),
        add("VSS >= 0 at the reported plans", vals["VSS"] >= -tolerance, f"VSS {vals['VSS']:,.2f}"),
        add("EVPI range includes non-negative values", vals["EVPI high"] >= -tolerance, f"EVPI {vals['EVPI']:,.2f} in [{vals['EVPI low']:,.2f}, {vals['EVPI high']:,.2f}]"),
    ]


def rounding(inst, res, m):
    """Round extra trips up to whole trucks and premium trucks up to cover them. Returns the cost added and whether it fits."""
    v = plan_values(m)
    up = {k: math.ceil(x - 1e-6) for k, x in v["extra_trips"].items()}
    added = sum(res.trip_cost[a] * (up[a, t] - v["extra_trips"][a, t]) for (a, t) in up)
    need, fits = 0.0, True
    for t in inst.periods:
        on_road = sum(n for (a, j), n in up.items() if j <= t <= j + 2 * inst.lanes[a].lead_time - 1)
        hired = max(math.ceil(v["extra_trucks"][t] - 1e-6), on_road)
        fits &= hired <= res.max_extra
        need += hired - v["extra_trucks"][t]
    return {"added_trip_cost": added, "added_premium_cost": res.premium_cost * need, "added_cost": added + res.premium_cost * need, "fits_limit": fits,
            "extra_trips": sum(v["extra_trips"].values()), "extra_trips_rounded": sum(up.values()), "premium_truck_days": sum(v["extra_trucks"].values())}
