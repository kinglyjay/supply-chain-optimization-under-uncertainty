"""Forecasts, error calibration and scenario generation.

Forecast rule (origin t0, horizon h), per market and family:
    forecast(t0 + h) = level(t0) * dow_index(weekday) * snap_uplift ^ snap_flag(t0 + h)
SNAP dates are published in advance, so using the horizon's flags is not leakage.
The level is the non-SNAP base level; the uplift is fitted on data up to the origin.

Error model, on the log scale, per family:
    log(D / F) at horizon h = sqrt(a) * iid + sqrt(b) * random_walk(h) - (a + b * h) / 2
so Var = a + b * h grows with horizon and E[D] = F. Random-walk increments share
a common factor across markets with weight rho.

What is real and what is assumed:
    The average error level and rho come from backtesting on training data only.
    The growth rate is an ASSUMPTION wherever the backtest shows less growth than
    the configured minimum ratio sigma(21) / sigma(1). M5 does not show growth
    for food products over 21 days, so growth there must not be reported as an
    empirical finding. The empirical fit is kept beside the model values.
"""
import numpy as np
import pandas as pd


def fit_forecast_terms(y, dow, closed, snap, dow_window, level_window):
    """Fit level, day-of-week index and SNAP uplift from the arrays passed in.

    Callers pass data up to the forecast origin only.
    """
    y_dow, dow_dow, snap_dow = y[-dow_window:], dow[-dow_window:], snap[-dow_window:]
    open_dow = ~closed[-dow_window:]
    means = np.array([y_dow[open_dow & (dow_dow == d)].mean() for d in range(7)])
    index = means / means.mean()
    adjusted = y_dow / index[dow_dow]
    uplift = adjusted[open_dow & (snap_dow == 1)].mean() / adjusted[open_dow & (snap_dow == 0)].mean()
    y_level, dow_level, snap_level = y[-level_window:], dow[-level_window:], snap[-level_window:]
    open_level = ~closed[-level_window:]
    factor = index[dow_level] * uplift**snap_level
    level = (y_level[open_level] / factor[open_level]).mean()
    return level, index, uplift


def snap_columns(config):
    """Calendar SNAP column for each market, from the market's state."""
    return {n["node_id"]: f"snap_{n['state']}" for n in config["nodes"] if n["node_type"] == "market"}


def flag_closures(history, threshold):
    """Mark days that are near-zero relative to the series median, such as Christmas."""
    median = history.groupby(["node_id", "product_id"])["m5_units"].transform("median")
    return (history["m5_units"] < threshold * median).astype(int)


def point_forecasts(history, calendar, cfg, snap_map):
    """Forecast horizon days. Demand comes from training rows only."""
    columns = sorted(set(snap_map.values()))
    train = history[history["day"] <= 0].merge(calendar[["day", "dow", *columns]], on="day")
    horizon = calendar[calendar["day"] > 0]
    rows, states, uplifts = [], [], []
    for (node, product), part in train.groupby(["node_id", "product_id"]):
        part = part.sort_values("day")
        column = snap_map[node]
        level, index, uplift = fit_forecast_terms(
            part["demand_cases"].to_numpy(),
            part["dow"].to_numpy(),
            part["is_closure"].to_numpy().astype(bool),
            part[column].to_numpy().astype(int),
            cfg["dow_window_days"],
            cfg["level_window_days"],
        )
        for day, dow, flag in zip(horizon["day"], horizon["dow"], horizon[column]):
            rows.append((node, product, int(day), level * index[dow] * uplift ** int(flag)))
        for d in range(7):
            states.append((node, product, d, index[d]))
        uplifts.append((node, product, column, uplift, level))
    forecasts = pd.DataFrame(rows, columns=["node_id", "product_id", "day", "forecast_cases"])
    dow_indices = pd.DataFrame(states, columns=["node_id", "product_id", "dow", "dow_index"])
    snap_uplifts = pd.DataFrame(uplifts, columns=["node_id", "product_id", "snap_column", "snap_uplift", "base_level_cases"])
    return forecasts, dow_indices, snap_uplifts


def backtest_errors(history, calendar, cfg, periods, snap_map):
    """Rolling-origin log errors from training data: arrays of shape (origins, periods)."""
    columns = sorted(set(snap_map.values()))
    train = history[history["day"] <= 0].merge(calendar[["day", "dow", *columns]], on="day")
    results = {}
    for (node, product), part in train.groupby(["node_id", "product_id"]):
        part = part.sort_values("day")
        y = part["demand_cases"].to_numpy()
        dow = part["dow"].to_numpy()
        closed = part["is_closure"].to_numpy().astype(bool)
        snap = part[snap_map[node]].to_numpy().astype(int)
        last_origin = len(y) - periods  # the last origin whose 21 days are all observed
        origins = [last_origin - i * cfg["backtest_step_days"] for i in range(cfg["backtest_origins"])]
        errors = np.full((len(origins), periods), np.nan)
        for row, origin in enumerate(origins):
            level, index, uplift = fit_forecast_terms(
                y[:origin], dow[:origin], closed[:origin], snap[:origin], cfg["dow_window_days"], cfg["level_window_days"]
            )
            future = np.arange(origin, origin + periods)
            forecast = level * index[dow[future]] * uplift ** snap[future]
            valid = ~closed[future] & (y[future] > 0)
            errors[row, valid] = np.log(y[future][valid] / forecast[valid])
        results[(node, product)] = errors
    return results


def growth_preserving_mean_variance(mean_variance, ratio, periods):
    """Return (a, b) with sigma(periods) / sigma(1) = ratio and unchanged mean variance over the horizon."""
    r2 = ratio**2
    mean_h = (periods + 1) / 2
    b = mean_variance / ((periods - r2) / (r2 - 1) + mean_h)
    return mean_variance - mean_h * b, b


def calibrate_error_model(errors, products, cfg, periods):
    """Set Var = a + b * h per family, and estimate the cross-market correlation rho."""
    horizons = np.arange(1, periods + 1)
    min_ratio = cfg["assumed_min_sigma_ratio_h21_to_h1"]
    calibration, curves = {}, []
    for product in products:
        stacked = np.vstack([e for (_, p), e in errors.items() if p == product])
        variance = np.nanvar(stacked, axis=0, ddof=1)
        fit_b, fit_a = np.polyfit(horizons, variance, 1)
        fit_a, fit_b = float(fit_a), float(fit_b)
        fit_ratio = float(np.sqrt((fit_a + fit_b * periods) / (fit_a + fit_b)))
        if fit_ratio >= min_ratio:
            a, b, growth_source = fit_a, fit_b, "empirical"
        else:
            a, b = growth_preserving_mean_variance(float(variance.mean()), min_ratio, periods)
            growth_source = "assumed"
        a, b = float(a), float(b)
        tail = cfg["correlation_h_start"] - 1
        means = [np.nanmean(e[:, tail:], axis=1) for (_, p), e in errors.items() if p == product]
        corr = np.corrcoef(np.vstack(means))
        rho = float(np.clip(corr[np.triu_indices_from(corr, k=1)].mean(), 0.0, 1.0))
        calibration[product] = {
            "a": a,
            "b": b,
            "rho": rho,
            "growth_source": growth_source,
            "empirical_fit_a": fit_a,
            "empirical_fit_b": fit_b,
            "empirical_fit_sigma_ratio": fit_ratio,
            "model_sigma_ratio": float(np.sqrt((a + b * periods) / (a + b))),
            "mean_bias_log": float(np.nanmean(stacked)),
            "empirical_sigma_h1": float(np.sqrt(variance[0])),
            "empirical_sigma_h21": float(np.sqrt(variance[-1])),
        }
        for h, v, bias in zip(horizons, variance, np.nanmean(stacked, axis=0)):
            curves.append((product, int(h), float(np.sqrt(v)), float(np.sqrt(a + b * h)), float(bias)))
    curve_frame = pd.DataFrame(curves, columns=["product_id", "horizon", "empirical_sigma", "fitted_sigma", "mean_log_error"])
    return calibration, curve_frame


def generate_scenarios(forecasts, calibration, products, config):
    """Scenario demand. Each scenario has its own random stream, so the first 20 of 30 are stable."""
    count = config["scenarios"]["count"]
    periods = config["horizon"]["periods"]
    seed = config["seed"]
    probability = 1.0 / count
    markets = sorted(forecasts["node_id"].unique())
    horizons = np.arange(1, periods + 1)
    table = forecasts.set_index(["node_id", "product_id", "day"])["forecast_cases"]
    rows = []
    for family_index, product in enumerate(products):
        params = calibration[product]
        a, b, rho = params["a"], params["b"], params["rho"]
        sigma = np.sqrt(a + b * horizons)
        for scenario in range(1, count + 1):
            rng = np.random.default_rng([seed, 1, family_index, scenario])
            common = rng.standard_normal(periods)
            idio = rng.standard_normal((len(markets), periods))
            noise = rng.standard_normal((len(markets), periods))
            if b >= 0:
                increments = np.sqrt(rho) * common + np.sqrt(1 - rho) * idio
                log_error = np.sqrt(b) * np.cumsum(increments, axis=1) + np.sqrt(a) * noise - 0.5 * sigma**2
            else:
                # A shrinking variance can't come from a random walk. Sensitivity case only:
                # keep the variance profile and market correlation, with no persistence over time.
                log_error = sigma * (np.sqrt(rho) * common + np.sqrt(1 - rho) * noise) - 0.5 * sigma**2
            for m, market in enumerate(markets):
                for t, day in enumerate(horizons):
                    forecast = table[(market, product, int(day))]
                    rows.append(
                        (scenario, market, product, int(day), round(forecast, 4), round(float(sigma[t]), 6),
                         round(float(forecast * np.exp(log_error[m, t])), 4), probability)
                    )
    columns = ["scenario_id", "node_id", "product_id", "day", "forecast_cases", "error_sigma_log", "demand_cases", "probability"]
    return pd.DataFrame(rows, columns=columns).sort_values(["scenario_id", "node_id", "product_id", "day"]).reset_index(drop=True)


def empirical_calibration(calibration):
    """The backtest's own fit, with no imposed growth, for the sensitivity case."""
    return {
        product: {**params, "a": params["empirical_fit_a"], "b": params["empirical_fit_b"], "growth_source": "empirical", "model_sigma_ratio": params["empirical_fit_sigma_ratio"]}
        for product, params in calibration.items()
    }


def generate_disruptions(config, plants):
    """One outage per every nth scenario, balanced across plant and duration."""
    cfg = config["disruptions"]
    count = config["scenarios"]["count"]
    step = config["scenarios"]["disruption_every_nth"]
    periods = config["horizon"]["periods"]
    rng = np.random.default_rng([config["seed"], 2])
    combos = [(plants[i % len(plants)], cfg["durations_days"][i % len(cfg["durations_days"])]) for i in range(len(plants) * len(cfg["durations_days"]))]
    rows = []
    for number, scenario in enumerate(range(step, count + 1, step)):
        plant, duration = combos[number % len(combos)]
        start = int(rng.integers(1, periods - duration + 2))
        rows.append(
            (f"OUT{number + 1:02d}", scenario, plant, start, duration, start + duration - 1,
             cfg["capacity_fraction_during_outage"], 1.0 / count)
        )
    columns = ["disruption_id", "scenario_id", "node_id", "start_day", "duration_days", "end_day", "capacity_fraction", "probability"]
    return pd.DataFrame(rows, columns=columns)
