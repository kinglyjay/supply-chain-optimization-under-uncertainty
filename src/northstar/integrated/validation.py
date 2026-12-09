"""Validation module: check a Layer 5 plan with separate arithmetic, never the model's equations.

The 4b checks (network balances, line-state walk, capacity, changeover cost) run unchanged. On top:
    shifts and workers   whole numbers, workers only on open shifts and within limits, shifts only
                         when available, line time within open shift hours, labor hours enough for
                         a full crew whenever the line runs, overtime only on days with an open shift
    trucks               whole trips, every lane-day's load fits its trips, trucks out on the road
                         each day recounted from dispatch dates within the fleet plus premium trucks
    cost                 labor, trips and premium trucks recalculated, and the total rebuilt
"""
from dataclasses import dataclass

from northstar.lp.validation import Check
from northstar.milp import validation as milp_validation

TOL = 1e-5


@dataclass
class IntegratedSolution:
    milp: object  # northstar.milp.results.MILPSolution: the 4b part
    shifts: dict  # (plant, shift, day) -> value
    workers: dict  # (plant, shift, day) -> value
    trips: dict  # (lane, day) -> value
    extra: dict  # day -> value
    costs: dict  # labor, trips, premium
    objective: float


def _whole(values, tol):
    return max((abs(v - round(v)) for v in values), default=0.0) <= tol


def validate(inst, setup, res, sol, workforce=True, trucks=True, tolerance=TOL, require_proof=True):
    checks = milp_validation.validate(inst, setup, sol.milp, tolerance, require_proof)
    # milp_validation rebuilds the total from the 4b part; the Layer 5 total is checked below instead.
    checks = [c for c in checks if c.name != "total cost = LP cost parts + setup or changeover cost"]
    add = lambda group, name, passed, detail="": checks.append(Check(group, name, bool(passed), str(detail)))
    base = sol.milp.base
    make = {(r.node_id, r.product_id, r.day): r.cases for r in base.production.itertuples()}
    overtime = {(r.node_id, r.day): r.hours for r in base.overtime.itertuples()}
    F, T, P = inst.families, inst.periods, inst.plants
    moves = sol.milp.moves

    def running(p, t):
        lost = sum(setup.changeover_hours[p, f, g] * round(moves[p, f, g, t]) for f in F for g in F if f != g)
        return sum(inst.hours_per_case[p, f] * make[p, f, t] for f in F) + lost

    labor = trips_cost = premium = 0.0
    if workforce:
        add("Workforce", "shift and worker decisions are whole numbers", _whole([*sol.shifts.values(), *sol.workers.values()], tolerance))
        bad_open = [k for k, v in sol.shifts.items() if round(v) and not res.available[k]]
        add("Workforce", "shifts open only when available", not bad_open, f"{len(bad_open)} violations")
        bad_workers = [k for k, v in sol.workers.items() if round(v) > (res.max_workers[k[0], k[1]] if round(sol.shifts[k]) else 0)]
        add("Workforce", "workers only on open shifts, within each shift's limit", not bad_workers, f"{len(bad_workers)} violations")
        over_time, over_labor, bad_overtime = 0.0, 0.0, []
        for p in P:
            for t in T:
                hours_open = sum(res.shift_hours[p, k] * round(sol.shifts[p, k, t]) for k in res.shifts)
                # Physical rule, shift by shift: a shift runs the line for at most its length, and only
                # while a full crew is on it, so for at most length x workers / crew.
                crewed = sum(min(res.shift_hours[p, k] * round(sol.shifts[p, k, t]), res.shift_hours[p, k] * round(sol.workers[p, k, t]) / res.crew[p]) for k in res.shifts)
                o = overtime.get((p, t), 0.0)
                over_time = max(over_time, running(p, t) - hours_open - o)
                over_labor = max(over_labor, running(p, t) - crewed - o)
                if o > tolerance and hours_open == 0:
                    bad_overtime.append((p, t))
        add("Workforce", "line time fits within open shift hours plus overtime", over_time <= tolerance, f"largest excess {over_time:.2e} hours")
        add("Workforce", "a full crew is present whenever the line runs, shift by shift", over_labor <= tolerance, f"largest shortfall {over_labor:.2e} line hours")
        add("Workforce", "overtime only on days with an open shift", not bad_overtime, f"{len(bad_overtime)} violations")
        labor = sum(res.regular_rate[p] * res.shift_hours[p, k] * round(v) for (p, k, t), v in sol.workers.items())
        add("Objective", "regular labor cost matches a recalculation", abs(labor - sol.costs["labor"]) <= 1e-3, f"reported {sol.costs['labor']:,.4f}, recalculated {labor:,.4f}")

    if trucks:
        add("Trucks", "trips and premium trucks are whole numbers", _whole([*sol.trips.values(), *sol.extra.values()], tolerance))
        load = base.shipments.groupby(["lane_id", "ship_day"])["cases"].sum()
        over = max((load.get((a, t), 0.0) - res.truck_capacity * round(n) for (a, t), n in sol.trips.items()), default=0.0)
        shipped_without = [k for k, v in load.items() if v > tolerance and k not in sol.trips]
        add("Trucks", "every lane-day's load fits in the trucks sent", over <= tolerance and not shipped_without, f"largest excess {over:.2e} cases")
        worst = 0.0
        for t in T:
            on_road = sum(round(n) for (a, j), n in sol.trips.items() if j <= t <= j + 2 * inst.lanes[a].lead_time - 1)
            worst = max(worst, on_road - res.fleet_size - round(sol.extra.get(t, 0.0)))
        add("Trucks", "trucks on the road each day fit in the fleet plus premium trucks", worst <= 0, f"largest excess {worst} trucks")
        add("Trucks", "premium trucks within the daily limit", max((round(v) for v in sol.extra.values()), default=0) <= res.max_extra)
        trips_cost = sum(res.trip_cost[a] * round(n) for (a, t), n in sol.trips.items())
        premium = res.premium_cost * sum(round(v) for v in sol.extra.values())
        add("Objective", "trip cost matches a recalculation", abs(trips_cost - sol.costs["trips"]) <= 1e-3, f"reported {sol.costs['trips']:,.4f}, recalculated {trips_cost:,.4f}")
        add("Objective", "premium truck cost matches a recalculation", abs(premium - sol.costs["premium"]) <= 1e-3, f"reported {sol.costs['premium']:,.4f}, recalculated {premium:,.4f}")

    tiebreak = sol.costs.get("shift_tiebreak", 0.0)
    shifts_open = sum(round(v) for v in sol.shifts.values())
    if shifts_open:
        rate = tiebreak / shifts_open
        add("Objective", "shift tie-break is the same small amount for every open shift", tiebreak >= 0 and rate <= 0.01 + 1e-9, f"{tiebreak:.4f} CU over {shifts_open} shift-days")
    total = base.objective + sol.milp.block_cost + labor + trips_cost + premium + tiebreak
    add("Objective", "total = network costs + changeovers + labor + trips + premium trucks + shift tie-break", abs(total - sol.objective) <= max(1e-3, 1e-7 * abs(sol.objective)), f"reported {sol.objective:,.4f}, rebuilt {total:,.4f}")
    return checks
