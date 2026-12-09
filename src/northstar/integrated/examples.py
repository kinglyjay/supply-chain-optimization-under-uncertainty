"""Hand-calculated examples for Layer 5. Each answer was worked out by hand before solving.

All use the Task 5 tiny network: plant P, DC D, market M, families A and B, lanes P-D and D-M of
1 day. Production costs 3 a case and takes 1 line hour. Goods made on day 1 reach the market on day 3.
With trucks on, the lane costs in the instance (1 and 2 a case) are the per-case handling part, and
trips are paid on top. Holding is 1 a case-day at the plant and 2 at the DC; markets hold no stock.
"""
from dataclasses import dataclass, replace

from northstar.lp.data import LPOptions
from northstar.milp.examples import A, tiny_instance, tiny_setup

from .data import ResourceData


def tiny_resources(inst, shifts=(1,), hours=8.0, crew=2.0, max_workers=3, wage=1.0, truck=10.0, fleet=10, max_extra=0, premium=20.0, pd_trip=5.0, dm_trip=7.0):
    p = inst.plants[0]
    return ResourceData(
        shifts=list(shifts), shift_hours={(p, k): hours for k in shifts}, crew={p: crew}, max_workers={(p, k): max_workers for k in shifts},
        regular_rate={p: wage}, available={(p, k, t): 1 for k in shifts for t in inst.periods},
        truck_capacity=truck, fleet_size=fleet, max_extra=max_extra, premium_cost=premium,
        trip_cost={"P-D": pd_trip, "D-M": dm_trip}, handling={"P-D": 1.0, "D-M": 2.0},
    )


@dataclass
class Example:
    name: str
    instance: object
    resources: ResourceData
    workforce: bool
    trucks: bool
    expected_objective: float
    working: str


def all_examples():
    def inst(horizon, demand, overtime=False, h_dc=2.0, penalty=100.0):
        base = tiny_instance(horizon, demand, capacity=100.0, overtime=overtime, overtime_cost=5.0, overtime_cap=4.0, h_dc=h_dc, penalty=penalty)
        return replace(base, options=replace(base.options, trip_cost_share=False))

    i1 = inst(3, {(A, 3): 3})
    i2 = inst(3, {(A, 3): 12})
    i3 = inst(3, {(A, 3): 10}, overtime=True)
    i4 = inst(3, {(A, 3): 15})
    i5 = inst(4, {(A, 3): 5, (A, 4): 5})
    i6 = inst(3, {(A, 3): 15})
    return [
        Example("L1 a part shift needs fewer workers", i1, tiny_resources(i1), True, False, 26.0,
                "3 cases, made on day 1: 3 line hours need a crew of 2, so 6 worker-hours, and 1 worker on an 8-hour shift gives 8. Cost 3 x 6 + 1 x 8 x 1 = 26. The deck's crew rule would staff 2 workers (34)."),
        Example("L2 a long day needs a second shift", i2, tiny_resources(i2, shifts=(1, 2)), True, False, 96.0,
                "12 line hours on day 1 can't fit in one 8-hour shift. Shift 1 runs 8 hours with 2 workers; shift 2 runs 4 hours with 1 worker. Cost 12 x 6 + 3 x 8 = 96."),
        Example("L3 overtime extends an open shift", i3, tiny_resources(i3), True, False, 86.0,
                "10 line hours with one 8-hour shift: 2 workers for 8 hours, plus 2 overtime hours at 5. Cost 10 x 6 + 16 + 10 = 86."),
        Example("L4 trips are whole trucks", i4, tiny_resources(i4), False, True, 114.0,
                "15 cases on 10-case trucks need 2 trips on each lane. Cost 15 x 3 + 15 x (1 + 2) + 2 x 5 + 2 x 7 = 114."),
        Example("L5 one full truck beats two half trucks", i5, tiny_resources(i5, pd_trip=15.0), False, True, 99.0,
                "5 cases due on days 3 and 4. Sending 10 on one P-D trip and holding 5 a day at the DC: 30 + 30 + 15 + 2 x 7 + 5 x 2 = 99. Two P-D trips would cost 104."),
        Example("L6 premium trucks cover a short fleet", i6, tiny_resources(i6, fleet=2, max_extra=2), False, True, 154.0,
                "15 cases need 2 trucks on each lane. The day 1 trucks are still out on day 2, when the D-M trucks leave, so 4 are on the road with a fleet of 2: hire 2 premium trucks at 20. Cost 45 + 45 + 24 + 40 = 154. Losing 5 cases instead would cost 500."),
    ]


__all__ = ["Example", "all_examples", "tiny_resources", "tiny_setup", "LPOptions"]
