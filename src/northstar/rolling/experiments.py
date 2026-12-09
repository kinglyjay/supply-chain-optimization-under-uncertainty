"""Experiments: each runs the three policies on the same realized demand and outages, and checks the accounts."""
import json

from . import policies
from . import simulator as sim


def experiment_inputs(cfg, scenarios, horizon=None):
    """name -> (realized demand, outages), built from the base scenario as decided (R2).

    horizon: keep only days up to it (the 14-day case, H1: the first 14 days of the same realized month)."""
    base = next(s for s in scenarios if s.id == cfg["base_scenario"])
    keep = lambda d: {k: v for k, v in d.items() if horizon is None or k[2] <= horizon}
    return {name: (keep(policies.realized_demand(base.demand, e["demand_multiplier"])), [tuple(o) for o in e["outages"]]) for name, e in cfg["experiments"].items()}


def run_experiment(name, inst, setup, res, forecast, demand, outages, oneshot_plans, oneshot_report, miles, cfg, s):
    """All three policies for one experiment. Returns {policy: (ledger, end stock)}. Runs in a worker process."""
    out = {}
    log = lambda msg: print(f"[{name}] {msg}", flush=True)
    log(f"rolling horizon: {inst.horizon} daily solves")
    out["Rolling horizon"] = policies.run_rolling(inst, setup, res, forecast, demand, outages, cfg, s, log=log)
    out["One-shot"] = policies.run_oneshot(inst, setup, res, oneshot_plans, oneshot_report, demand, outages)
    out["Siloed rules"] = policies.run_siloed(inst, setup, res, forecast, demand, outages, miles)
    log("done")
    return name, out


def conservation(inst, ledger, end_stock, siloed=False):
    """Cases in = cases out, over the whole run: opening stock + opening pipeline + production
    = delivered to customers + closing stock (+ still on the road for the siloed baseline, which stops at the last day)."""
    opening = sum(inst.initial_inventory.get((n, f), 0.0) for n in inst.stock_nodes for f in inst.families) + sum(inst.initial_pipeline.values())
    made = sum(d["production_cases"] for d in ledger.days)
    delivered = sum(d["on_time"] + d["late_cases"] for d in ledger.days)
    closing = sum(end_stock.values())
    return opening + made, delivered + closing


def to_json(ledger):
    return {"days": ledger.days, "plan_changes": ledger.plan_changes, "solves": ledger.solves, "notes": ledger.notes}


def from_json(data):
    led = sim.Ledger()
    led.days, led.plan_changes, led.solves, led.notes = data["days"], [tuple(x) for x in data["plan_changes"]], [tuple(x) for x in data["solves"]], data.get("notes", [])
    return led


def save(path, results):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {exp: {pol: {"ledger": to_json(led), "end_stock": [[list(k), v] for k, v in stock.items()]} for pol, (led, stock) in pols.items()} for exp, pols in results.items()}
    path.write_text(json.dumps(data), encoding="utf-8")


def load(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    return {exp: {pol: (from_json(v["ledger"]), {tuple(k): c for k, c in v["end_stock"]}) for pol, v in pols.items()} for exp, pols in data.items()}
