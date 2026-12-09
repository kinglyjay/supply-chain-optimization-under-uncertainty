"""Data module: the extra numbers Layer 4 needs, on top of the LP instance.

Kept separate from LPInstance so the LP's data, and so its constraints, are not touched.
"""
from dataclasses import dataclass
from pathlib import Path

from northstar.data import validate


@dataclass(frozen=True)
class SetupData:
    setup_cost: dict  # (plant, family) -> CU per setup, used by Layer 4a
    changeover_hours: dict  # (plant, from family, to family) -> line hours, Layer 4b
    changeover_cost: dict  # (plant, from family, to family) -> CU per changeover, Layer 4b
    initial_setup: dict  # plant -> family the line is configured for at the start of day 1
    setup_hours: dict  # (plant, family) -> line hours per setup. Zero in the base 4a


def load_setup_data(root, config, tightness=None, preset=None):
    """Read setup and changeover rows from the same tables, and preset, as the LP."""
    tightness = config["lp"]["tightness_c"] if tightness is None else tightness
    final = Path(root) / config["paths"]["final_dir"]
    tables = validate.load_preset(final, Path(root) / config["paths"]["sensitivity_dir"], preset) if preset else validate.load_tables(final)
    production = tables["production_params"].query("tightness_c == @tightness")
    if production.empty:
        raise ValueError(f"No production_params rows for tightness C = {tightness}")
    changeover = tables["changeover"]
    start = production[production["initial_setup"] == 1]
    return SetupData(
        setup_cost={(r.node_id, r.product_id): float(r.setup_cost) for r in production.itertuples()},
        changeover_hours={(r.node_id, r.from_product_id, r.to_product_id): float(r.changeover_hours) for r in changeover.itertuples()},
        changeover_cost={(r.node_id, r.from_product_id, r.to_product_id): float(r.changeover_cost) for r in changeover.itertuples()},
        initial_setup=dict(zip(start["node_id"], start["product_id"])),
        setup_hours={(r.node_id, r.product_id): 0.0 for r in production.itertuples()},
    )


def with_mean_setup_hours(setup):
    """Sensitivity on 4a: charge each setup the mean changeover time into that family."""
    hours = {}
    for (p, f) in setup.setup_hours:
        into = [h for (q, _, g), h in setup.changeover_hours.items() if q == p and g == f]
        hours[(p, f)] = sum(into) / len(into)
    return SetupData(setup.setup_cost, setup.changeover_hours, setup.changeover_cost, setup.initial_setup, hours)
