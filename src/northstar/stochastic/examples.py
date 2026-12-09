"""Hand-calculated examples for Layer 6. Each answer was worked out by hand before solving.

Both use the Task 5 tiny network: plant P, DC D, market M, family A, lanes P-D and D-M of 1 day.
A case costs 3 to make, 1 + 2 to move, and takes 1 line hour. Holding is 1 a case-day at the plant and
2 at the DC; the market holds no stock. A lost case costs 16. One 8-hour shift with a crew of 2 at
1 CU per worker-hour: a worker costs 8 a day and lets the line run 4 hours (labor-hours rule).
Trips cost nothing here (100-case trucks, free trips), so only labor is a stage-1 decision that matters.
"""
from dataclasses import dataclass, replace

from northstar.integrated.examples import tiny_resources
from northstar.milp.examples import A, tiny_instance, tiny_setup

from .scenarios import Outage, Scenario

SETTINGS = {"engine": "highs", "threads": None, "mip_gap": 1e-9, "shift_tiebreak": 0.0, "fill_penalty_price_multiple": 1.0,
            "ev_seconds": 60, "recourse_seconds": 60, "ws_seconds": 60, "sp_seconds": 60}


@dataclass
class Example:
    name: str
    instance: object
    setup: object
    resources: object
    scenarios: list
    expected: dict  # EV, EEV, WS, SP, VSS, EVPI
    working: str


def _inst(horizon):
    base = tiny_instance(horizon, {}, capacity=100.0, penalty=16.0)
    return replace(base, options=replace(base.options, trip_cost_share=False))


def _demand(inst, cases, day):
    return {k: (float(cases) if k == ("M", A, day) else 0.0) for k in inst.demand}


def all_examples():
    i1 = _inst(3)
    s1 = [Scenario(1, 0.5, _demand(i1, 1, 3)), Scenario(2, 0.5, _demand(i1, 7, 3))]
    i2 = _inst(4)
    s2 = [Scenario(1, 0.5, _demand(i2, 4, 4)), Scenario(2, 0.5, _demand(i2, 4, 4), Outage("P", 2, 2, 0.0))]
    res = lambda i: tiny_resources(i, truck=100.0, fleet=10, max_extra=0, pd_trip=0.0, dm_trip=0.0)
    return [
        Example("S1 uncertain demand: staff for the high case", i1, tiny_setup(start=A), res(i1), s1,
                {"EV": 32.0, "EEV": 47.0, "WS": 36.0, "SP": 40.0, "VSS": 7.0, "EVPI": 4.0},
                "Demand of 1 or 7 cases on day 3, 1/2 each, so everything is made on day 1, within one 8-hour shift. Workers are fixed in stage 1. "
                "EV (mean 4 cases): 1 worker runs 4 hours, 4 x 6 + 8 = 32. EEV with 1 worker: low 6 + 8 = 14, high 4 x 6 + 8 + 3 lost x 16 = 80, mean 47. "
                "SP: 2 workers cost (6 + 16 + 42 + 16) / 2 = 40, cheaper than 1 (47). WS: 1 worker for low (14), 2 for high (58), mean 36. "
                "VSS = 47 - 40 = 7, EVPI = 40 - 36 = 4."),
        Example("S2 outage risk: don't staff the risky day", i2, tiny_setup(start=A), res(i2), s2,
                {"EV": 32.0, "EEV": 52.0, "WS": 34.0, "SP": 36.0, "VSS": 16.0, "EVPI": 2.0},
                "4 cases due on day 4, made on day 1 (held a day at the plant, +4) or day 2. Scenario 2 loses the plant on day 2, 1/2 each. "
                "EV sees half of day 2's hours, still plenty, so it staffs day 2: 24 + 8 = 32. EEV: no outage 32; outage 8 wasted wages + 4 x 16 lost = 72; mean 52. "
                "SP staffs day 1: 24 + 8 + 4 = 36 in both. WS: 32 and 36, mean 34. VSS = 52 - 36 = 16, EVPI = 36 - 34 = 2."),
    ]
