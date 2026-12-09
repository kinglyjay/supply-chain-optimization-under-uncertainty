"""Extract and aggregate real demand and prices from the M5 archive."""
import hashlib
import zipfile

import numpy as np
import pandas as pd


def file_md5(path):
    digest = hashlib.md5()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def store_to_market(config):
    return {store: n["node_id"] for n in config["nodes"] for store in n["m5_stores"]}


def category_to_product(config):
    return {p["m5_category"]: p["product_id"] for p in config["products"]}


def read_sales_and_calendar(zip_path):
    with zipfile.ZipFile(zip_path) as archive:
        with archive.open("calendar.csv") as handle:
            calendar = pd.read_csv(handle)
        with archive.open("sales_train_evaluation.csv") as handle:
            sales = pd.read_csv(handle)
    return sales, calendar


def read_prices(zip_path):
    with zipfile.ZipFile(zip_path) as archive:
        with archive.open("sell_prices.csv") as handle:
            return pd.read_csv(handle)


def build_calendar(raw_calendar, sales, origin):
    """Keep M5 days that have sales; re-index so day 0 is the last training day."""
    day_columns = [c for c in sales.columns if c.startswith("d_")]
    frame = raw_calendar.iloc[: len(day_columns)].copy()
    assert list(frame["d"]) == day_columns, "calendar and sales days are misaligned"
    frame["day"] = np.arange(1, len(frame) + 1) - origin
    dates = pd.to_datetime(frame["date"])
    frame["dow"] = dates.dt.dayofweek
    frame["weekday"] = dates.dt.day_name()
    frame["period"] = np.where(frame["day"] <= 0, "history", "horizon")
    events = frame[["event_name_1", "event_name_2"]]
    frame["event_name"] = events.apply(lambda r: "; ".join(r.dropna().astype(str)), axis=1)
    frame = frame.rename(columns={"d": "m5_d"})
    return frame[
        ["day", "m5_d", "date", "weekday", "dow", "wm_yr_wk", "period", "event_name", "snap_CA", "snap_TX", "snap_WI"]
    ].reset_index(drop=True)


def aggregate_demand(sales, calendar, config):
    """Sum item-level unit sales into market x family x day."""
    markets, products = store_to_market(config), category_to_product(config)
    used = sales[sales["store_id"].isin(markets) & sales["cat_id"].isin(products)]
    day_columns = list(calendar["m5_d"])
    grouped = used.groupby([used["store_id"].map(markets), used["cat_id"].map(products)])[day_columns].sum()
    grouped.index.names = ["node_id", "product_id"]
    long = grouped.stack().rename("m5_units").reset_index().rename(columns={"level_2": "m5_d"})
    long = long.merge(calendar[["m5_d", "day"]], on="m5_d").drop(columns="m5_d")
    long["m5_units"] = long["m5_units"].astype(int)
    return long.sort_values(["node_id", "product_id", "day"]).reset_index(drop=True)


def sales_weighted_prices(sales, calendar, prices, config, window_days):
    """Sales-weighted price per M5 unit over the last training days (no holdout data)."""
    markets, products = store_to_market(config), category_to_product(config)
    window = calendar[(calendar["day"] <= 0) & (calendar["day"] > -window_days)]
    used = sales[sales["store_id"].isin(markets) & sales["cat_id"].isin(products)]
    keys = used[["store_id", "item_id", "cat_id"]].reset_index(drop=True)
    frames = []
    for week, days in window.groupby("wm_yr_wk")["m5_d"]:
        frame = keys.copy()
        frame["wm_yr_wk"] = week
        frame["units"] = used[list(days)].sum(axis=1).to_numpy()
        frames.append(frame[frame["units"] > 0])
    weekly = pd.concat(frames, ignore_index=True)
    merged = weekly.merge(prices, on=["store_id", "item_id", "wm_yr_wk"], how="left")
    missing = int(merged["sell_price"].isna().sum())
    if missing:
        raise ValueError(f"{missing} store-item-weeks have sales but no price")
    merged["revenue"] = merged["units"] * merged["sell_price"]
    merged["node_id"] = merged["store_id"].map(markets)
    merged["product_id"] = merged["cat_id"].map(products)
    totals = merged.groupby(["node_id", "product_id"])[["revenue", "units"]].sum()
    totals["price_per_unit"] = totals["revenue"] / totals["units"]
    return totals["price_per_unit"].reset_index()
