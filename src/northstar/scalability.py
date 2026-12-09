"""Task 10 Part B: build NorthStar instances of growing size and measure how hard they are to solve.

Instances are cut from (or extended beyond) the full data, one dimension at a time:
    horizon     7 .. 42 days; days beyond 21 repeat the 21-day forecast (synthetic, labelled as such)
    markets     the first k of M1..M5
    products    F1 only, or F1 and F2
    plants      P1 only, or both
    DCs         D1 only, or both
    scenarios   the first n of the 30 (two-stage stochastic model, Task 7)
The 95% target is switched off in these instances so cut-down networks can't be infeasible: the
point is computation, not plan quality. Memory is the solver process's peak resident memory above
its level before the build (HiGHS runs in-process, so this includes the solver).
"""
import threading
import time
from dataclasses import replace

import psutil


def subset(inst, setup, markets=None, families=None, plants=None, dcs=None, horizon=None):
    markets = markets or inst.markets
    families = families or inst.families
    plants = plants or inst.plants
    dcs = dcs or inst.dcs
    H = horizon or inst.horizon
    keep = set(markets) | set(plants) | set(dcs)
    lanes = {a: l for a, l in inst.lanes.items() if l.origin in keep and l.dest in keep}
    base_days = inst.periods
    day = lambda t: base_days[(t - 1) % len(base_days)]  # beyond the data: repeat the forecast
    demand = {(k, f, t): inst.demand[k, f, day(t)] for k in markets for f in families for t in range(1, H + 1)}
    nodes = [*plants, *dcs, *markets]
    fk = lambda d: {k: v for k, v in d.items() if k[0] in keep and (len(k) < 2 or k[1] in families or k[1] in keep)}
    new = replace(
        inst, periods=list(range(1, H + 1)), plants=list(plants), dcs=list(dcs), markets=list(markets), families=list(families), lanes=lanes,
        hours_per_case={k: v for k, v in inst.hours_per_case.items() if k[0] in plants and k[1] in families},
        unit_cost={k: v for k, v in inst.unit_cost.items() if k[0] in plants and k[1] in families},
        line_hours={p: inst.line_hours[p] for p in plants},
        holding_cost={k: v for k, v in inst.holding_cost.items() if k[0] in nodes and k[1] in families},
        initial_inventory={k: v for k, v in inst.initial_inventory.items() if k[0] in nodes and k[1] in families},
        storage={n: inst.storage[n] for n in nodes}, demand=demand,
        shortage_penalty={k: v for k, v in inst.shortage_penalty.items() if k[0] in markets and k[1] in families},
        fill_rate={k: 0.0 for k in markets},
        initial_pipeline={k: v for k, v in inst.initial_pipeline.items() if k[0] in lanes and k[1] in families and k[2] <= H},
        dock={n: inst.dock[n] for n in nodes if n in inst.dock},
        overtime_cap={p: inst.overtime_cap[p] for p in plants}, overtime_cost={p: inst.overtime_cost[p] for p in plants},
        ending_stock={k: v for k, v in inst.ending_stock.items() if k[0] in nodes and k[1] in families},
    )
    new_setup = replace(
        setup, setup_cost={k: v for k, v in setup.setup_cost.items() if k[0] in plants and k[1] in families},
        changeover_hours={k: v for k, v in setup.changeover_hours.items() if k[0] in plants and k[1] in families and k[2] in families},
        changeover_cost={k: v for k, v in setup.changeover_cost.items() if k[0] in plants and k[1] in families and k[2] in families},
        initial_setup={p: (setup.initial_setup[p] if setup.initial_setup[p] in families else families[0]) for p in plants},
        setup_hours={k: v for k, v in setup.setup_hours.items() if k[0] in plants and k[1] in families},
    )
    return new, new_setup


class PeakMemory:
    """Peak resident memory of this process while the block runs, above its level at the start (MB)."""

    def __enter__(self):
        self.proc = psutil.Process()
        self.start = self.proc.memory_info().rss
        self.peak = self.start
        self.running = True
        self.thread = threading.Thread(target=self._watch, daemon=True)
        self.thread.start()
        return self

    def _watch(self):
        while self.running:
            self.peak = max(self.peak, self.proc.memory_info().rss)
            time.sleep(0.05)

    def __exit__(self, *exc):
        self.running = False
        self.thread.join()
        self.peak = max(self.peak, self.proc.memory_info().rss)
        self.mb = (self.peak - self.start) / 2**20
        return False


def count_integers(m):
    import pyomo.environ as pyo

    return sum(1 for v in m.component_data_objects(pyo.Var) if v.is_integer() and not v.fixed)
