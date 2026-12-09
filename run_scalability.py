"""Task 10 Part B: scalability. See docs/scalability.md.

    python run_scalability.py [--seconds 120] [--engine highs]

Deterministic dimensions use the 4a lot-sizing MILP (setups; handles any number of products); the
scenario dimension uses the Task 7 two-stage stochastic model. Each instance is solved once with a time
limit; size, time, gap and peak memory are recorded. Writes results/scalability/.
"""
import argparse
import sys
import time
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from northstar import scalability as scl  # noqa: E402
from northstar.data import generate  # noqa: E402
from northstar.data.report import COLORS  # noqa: E402
from northstar.integrated import data as int_data  # noqa: E402
from northstar.lp import data as lp_data  # noqa: E402
from northstar.milp import data as milp_data  # noqa: E402
from northstar.milp import model as milp_model  # noqa: E402
from northstar.milp import solver  # noqa: E402
from northstar.milp.reporting import _style  # noqa: E402
from northstar.stochastic import model as sm  # noqa: E402
from northstar.stochastic import scenarios as sc  # noqa: E402
from northstar.stochastic import solve as ss  # noqa: E402

OUT = ROOT / "results" / "scalability"


def run_one(label, dimension, value, build, seconds, engine):
    t0 = time.perf_counter()
    with scl.PeakMemory() as mem:
        m = build()
        built = time.perf_counter() - t0
        r = solver.solve(m, seconds, 1e-4, engine=engine)
    row = {"Dimension": dimension, "Value": value, "Instance": label, "Variables": m.nvariables(), "Constraints": m.nconstraints(), "Integer variables": scl.count_integers(m),
           "Status": r.status, "Objective": r.objective, "Bound": r.bound, "Gap": r.gap, "Build seconds": round(built, 2), "Solve seconds": round(r.seconds, 2),
           "Peak memory (MB)": round(mem.mb, 1), "Engine": engine, "Time limit (s)": seconds}
    print(f"  {label}: {row['Variables']} vars, {row['Constraints']} cons, {r.status}, gap {r.gap}, {r.seconds:.1f} s, {mem.mb:.0f} MB", flush=True)
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=120)
    ap.add_argument("--engine", default="highs")
    args = ap.parse_args()
    config = generate.load_config(ROOT)
    base = lp_data.load_instance(ROOT, config)
    setup = milp_data.load_setup_data(ROOT, config)
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []

    def det(label, dimension, value, **kw):
        inst, st = scl.subset(base, setup, **kw)
        rows.append(run_one(label, dimension, value, lambda: milp_model.build_setup_model(inst, st), args.seconds, args.engine))

    print("Horizon (4a MILP; beyond 21 days the forecast repeats)", flush=True)
    for H in (7, 14, 21, 28, 42):
        det(f"horizon {H} days", "Horizon (days)", H, horizon=H)
    print("Markets", flush=True)
    for k in range(1, len(base.markets) + 1):
        det(f"{k} market(s)", "Markets", k, markets=base.markets[:k])
    print("Products", flush=True)
    for k in (1, 2):
        det(f"{k} product(s)", "Products", k, families=base.families[:k])
    print("Plants", flush=True)
    for k in (1, 2):
        det(f"{k} plant(s)", "Plants", k, plants=base.plants[:k])
    print("DCs", flush=True)
    for k in (1, 2):
        det(f"{k} DC(s)", "DCs", k, dcs=base.dcs[:k])

    print("Scenarios (Task 7 two-stage model)", flush=True)
    inst5 = lp_data.with_late_delivery(lp_data.load_instance(ROOT, config, options=replace(lp_data.base_options(config), trip_cost_share=False)), config)
    res = int_data.load_resources(ROOT, config, inst5)
    s = {**config["stochastic"], "shift_tiebreak": config["integrated"]["shift_tiebreak"], "engine": args.engine}
    for n in (1, 2, 3, 5, 10):
        scen = sc.load_scenarios(ROOT, config, count=n)

        def build(scen=scen):
            blocks = {x.id: ss._block(inst5, setup, res, x, s, integer=False) for x in scen}
            return sm.build_sp(blocks, {x.id: x.probability for x in scen})

        rows.append(run_one(f"{n} scenario(s)", "Scenarios", n, build, args.seconds, args.engine))

    frame = pd.DataFrame(rows)
    frame.to_csv(OUT / "scalability.csv", index=False, lineterminator="\n")

    _style()
    fig, axes = plt.subplots(1, 3, figsize=(13, 4))
    for i, (dim, part) in enumerate(frame.groupby("Dimension", sort=False)):
        c = COLORS[i % len(COLORS)] if i < len(COLORS) else None
        axes[0].plot(part["Variables"], part["Solve seconds"], marker="o", color=c, label=dim)
        axes[1].plot(part["Variables"], part["Gap"].fillna(0) * 100, marker="o", color=c, label=dim)
        axes[2].plot(part["Variables"], part["Peak memory (MB)"], marker="o", color=c, label=dim)
    for ax, ylab in zip(axes, ["Solve time (s)", "Gap at the time limit (%)", "Peak memory (MB)"]):
        ax.set_xscale("log")
        ax.set_xlabel("Variables (log scale)")
        ax.set_ylabel(ylab)
    axes[0].set_yscale("log")
    axes[0].axhline(args.seconds, color="#b9b8b3", linestyle="--", linewidth=1)
    axes[2].legend(frameon=False, fontsize=8)
    fig.suptitle(f"Model size against solver performance ({args.engine}, {args.seconds:.0f} s limit)")
    fig.tight_layout()
    fig.savefig(OUT / "size_vs_performance.png", bbox_inches="tight")
    plt.close(fig)
    print(frame[["Instance", "Variables", "Constraints", "Integer variables", "Status", "Gap", "Solve seconds", "Peak memory (MB)"]].to_string(index=False), flush=True)


if __name__ == "__main__":
    main()
