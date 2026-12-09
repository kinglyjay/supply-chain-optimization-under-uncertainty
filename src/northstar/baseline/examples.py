"""The hand-checked trace for the siloed baseline. Worked out by hand before the code ran.

One plant P, one DC D, one market M, families A and B (B has no demand), 5 days.
Lanes P-D and D-M take 1 day. Market demand for A is 10 a day. Opening stock: M 10, D 20.
Market safety stock 5, DC 0. Orders bring stock up to the reorder point plus 2 days of demand.

Market reorder point = demand over the next 2 days (lead time 1 + review 1) + 5 = 25; target 45.
DC reorder point = market demand over the next 2 days + 0 = 20; target 40.

Day 1  M sells 10, has 0, orders 45. D ships its 20, still owes 25. D's position 0 - 25 = -25,
       so it orders 65. P makes 65 and ships it.
Day 2  M gets 20, sells 10, has 10. Position 10 + 25 owed = 35 > 25: no order. D gets 65, ships
       the 25 owed, keeps 40. Position 40 > 20: no order. P makes nothing.
Day 3  M gets 25, sells 10, has 25: orders 20. D ships 20, keeps 20, orders 20. P makes 20, ships.
Day 4  M gets 20, sells 10, has 35. D gets 20, has 40. No orders.
Day 5  M sells 10, has 25, orders 20. Nothing can ship: it would arrive on day 6. D's position
       40 - 20 = 20 orders 20. P makes 20 and keeps it.
"""
import pandas as pd

from northstar.lp.data import Lane, LPInstance, LPOptions
from northstar.milp.examples import tiny_setup

from . import policy

EXPECTED = {  # day -> (M stock, D stock, P stock, made, shipped P-D, shipped D-M)
    1: (0, 0, 0, 65, 65, 20),
    2: (10, 40, 0, 0, 0, 25),
    3: (25, 20, 0, 20, 20, 20),
    4: (35, 40, 0, 0, 0, 0),
    5: (25, 40, 20, 20, 0, 0),
}


def trace_instance():
    families = ["A", "B"]
    return LPInstance(
        periods=[1, 2, 3, 4, 5], plants=["P"], dcs=["D"], markets=["M"], families=families,
        lanes={"P-D": Lane("P", "D", 1, 1.0), "D-M": Lane("D", "M", 1, 2.0)},
        hours_per_case={("P", f): 1.0 for f in families}, unit_cost={("P", f): 3.0 for f in families}, line_hours={"P": 100.0},
        holding_cost={(n, f): 1.0 for n in "PDM" for f in families},
        initial_inventory={("P", "A"): 0.0, ("P", "B"): 0.0, ("D", "A"): 20.0, ("D", "B"): 0.0, ("M", "A"): 10.0, ("M", "B"): 0.0},
        storage={"P": 1000.0, "D": 1000.0, "M": 1000.0},
        demand={("M", f, t): (10.0 if f == "A" else 0.0) for f in families for t in range(1, 6)},
        shortage_penalty={("M", f): 100.0 for f in families}, fill_rate={"M": 0.0},
        ending_stock={("M", "A"): 5.0}, options=LPOptions(market_stock=True),
    )


def check_hand_trace():
    inst = trace_instance()
    sim = policy.simulate(inst, tiny_setup(start="A"), policy.PolicySettings())
    stock = {(r.node_id, r.day): r.cases for r in sim.inventory[sim.inventory["product_id"] == "A"].itertuples()}
    made = {r.day: r.cases for r in sim.production[sim.production["product_id"] == "A"].itertuples()}
    sent = sim.shipments[sim.shipments["product_id"] == "A"].groupby(["lane_id", "ship_day"])["cases"].sum()
    rows, ok = [], True
    for day, expected in EXPECTED.items():
        got = (stock["M", day], stock["D", day], stock["P", day], made[day], sent.get(("P-D", day), 0.0), sent.get(("D-M", day), 0.0))
        match = all(abs(a - b) < 1e-9 for a, b in zip(got, expected))
        ok = ok and match
        rows.append({"Day": day, "Hand: M, D, P stock": "%g, %g, %g" % expected[:3], "Simulated": "%g, %g, %g" % got[:3],
                     "Hand: made, P-D, D-M": "%g, %g, %g" % expected[3:], "Simulated ": "%g, %g, %g" % got[3:], "Match": "Yes" if match else "NO"})
    return pd.DataFrame(rows), ok
