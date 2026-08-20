"""Load the raw CSVs into SQLite and build one wide analysis table.

Design note. Every date calculation happens here, in Python, and lands as a
plain column. The SQL files downstream then only need GROUP BY and window
functions, which behave the same on SQLite, DuckDB and Postgres. Doing it the
other way round means rewriting every query when the warehouse changes.
"""

from __future__ import annotations

import sqlite3

import numpy as np
import pandas as pd

from src import config

DATE_COLUMNS = {
    "orders": [
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    ],
    "order_reviews": ["review_creation_date", "review_answer_timestamp"],
    "order_items": ["shipping_limit_date"],
}


def raw_data_present() -> bool:
    return all((config.RAW_DIR / f).exists() for f in config.REQUIRED_TABLES.values())


def _parse_dates(df: pd.DataFrame, table: str, columns: list[str]) -> pd.DataFrame:
    """Parse timestamp columns and shout if any values are silently lost.

    pandas infers a single format from the first non-null value. Any row that
    does not match becomes NaT under errors="coerce" - no warning, no error,
    the row just quietly leaves the analysis. format="mixed" parses each value
    on its own terms, and the count check catches whatever still fails.
    """
    for col in columns:
        if col not in df.columns:
            continue
        before = df[col].notna().sum()
        df[col] = pd.to_datetime(df[col], errors="coerce", format="mixed")
        lost = before - df[col].notna().sum()
        if lost:
            print(f"  warning: {table}.{col} - {lost:,} value(s) failed to parse as a date")
    return df


def read_raw() -> dict[str, pd.DataFrame]:
    frames = {}
    for table, filename in config.REQUIRED_TABLES.items():
        df = pd.read_csv(config.RAW_DIR / filename)
        frames[table] = _parse_dates(df, table, DATE_COLUMNS.get(table, []))
    return frames


def _bucket_delay(days: pd.Series) -> pd.Series:
    """Map a signed delay in days onto the reporting buckets.

    pd.cut with right=False so that 0 lands in the "0-3 days early" bucket
    rather than being counted as late. An order that arrives exactly on the
    promised date is on time, not one day late.
    """
    return pd.cut(
        days,
        bins=config.DELAY_BUCKET_EDGES,
        labels=config.DELAY_BUCKET_LABELS,
        right=False,
    )


def build_order_facts(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    orders = frames["orders"]
    customers = frames["customers"]
    items = frames["order_items"]
    payments = frames["order_payments"]
    reviews = frames["order_reviews"]

    # One row per order, with revenue rolled up from the line items.
    item_agg = items.groupby("order_id").agg(
        n_items=("order_item_id", "count"),
        gross_price=("price", "sum"),
        freight=("freight_value", "sum"),
    )

    pay_agg = payments.groupby("order_id").agg(
        payment_value=("payment_value", "sum"),
        installments=("payment_installments", "max"),
    )
    pay_type = (
        payments.sort_values("payment_sequential")
        .groupby("order_id")["payment_type"]
        .first()
        .rename("payment_type")
    )

    # An order can pick up more than one review in the raw export. Keep the
    # first by creation date so the grain stays one row per order.
    review_first = (
        reviews.sort_values("review_creation_date")
        .drop_duplicates("order_id", keep="first")
        .set_index("order_id")[["review_score"]]
    )

    df = (
        orders.merge(
            customers[["customer_id", "customer_unique_id", "customer_state"]],
            on="customer_id",
            how="left",
            # m:1 rather than 1:1. Olist happens to issue one customer_id per
            # order so it is 1:1 in practice, but asserting that buys nothing
            # and breaks the load if the export ever changes. What matters is
            # that the right-hand side is unique, which m:1 does check.
            validate="m:1",
        )
        .join(item_agg, on="order_id")
        .join(pay_agg, on="order_id")
        .join(pay_type, on="order_id")
        .join(review_first, on="order_id")
    )

    # -- derived time columns ---------------------------------------------
    df["purchase_month"] = df["order_purchase_timestamp"].dt.strftime("%Y-%m")
    df["purchase_date"] = df["order_purchase_timestamp"].dt.strftime("%Y-%m-%d")

    df["delivery_days"] = (
        df["order_delivered_customer_date"] - df["order_purchase_timestamp"]
    ).dt.days
    df["promised_days"] = (
        df["order_estimated_delivery_date"] - df["order_purchase_timestamp"]
    ).dt.days
    df["delay_days"] = (
        df["order_delivered_customer_date"] - df["order_estimated_delivery_date"]
    ).dt.days

    df["delay_bucket"] = _bucket_delay(df["delay_days"]).astype(object)
    df["is_late"] = np.where(df["delay_days"].notna(), (df["delay_days"] > 0).astype(int), None)
    df["is_delivered"] = (df["order_status"] == "delivered").astype(int)

    # Fulfilment stages, taken from the timestamps rather than order_status.
    # A timestamp is evidence the step actually happened; the status field
    # only tells you where the order stopped.
    df["reached_approved"] = df["order_approved_at"].notna().astype(int)
    df["reached_shipped"] = df["order_delivered_carrier_date"].notna().astype(int)
    df["reached_delivered"] = df["order_delivered_customer_date"].notna().astype(int)
    df["is_poor_review"] = np.where(
        df["review_score"].notna(),
        (df["review_score"] <= config.POOR_REVIEW_MAX).astype(float),
        np.nan,
    )

    # -- customer sequencing ----------------------------------------------
    # Ordering by timestamp then order_id keeps this deterministic when two
    # orders share a timestamp, which does happen in the raw file.
    df = df.sort_values(["customer_unique_id", "order_purchase_timestamp", "order_id"])
    df["order_seq"] = df.groupby("customer_unique_id").cumcount() + 1

    first_purchase = df.groupby("customer_unique_id")["order_purchase_timestamp"].transform("min")
    df["cohort_month"] = first_purchase.dt.strftime("%Y-%m")
    df["months_since_first"] = (
        (df["order_purchase_timestamp"].dt.year - first_purchase.dt.year) * 12
        + (df["order_purchase_timestamp"].dt.month - first_purchase.dt.month)
    )

    df["revenue"] = df["payment_value"].fillna(df["gross_price"].fillna(0) + df["freight"].fillna(0))

    # Recency is anchored on the last purchase in the dataset, not on today.
    # The Olist export ends in 2018; using the real current date would drop
    # every customer into the worst recency bucket and flatten the whole
    # segmentation. Storing the offset per order keeps the SQL engine-agnostic.
    snapshot = df["order_purchase_timestamp"].max()
    df["days_to_snapshot"] = (snapshot - df["order_purchase_timestamp"]).dt.days

    keep = [
        "order_id",
        "customer_unique_id",
        "customer_state",
        "order_status",
        "is_delivered",
        "reached_approved",
        "reached_shipped",
        "reached_delivered",
        "purchase_date",
        "purchase_month",
        "days_to_snapshot",
        "cohort_month",
        "months_since_first",
        "order_seq",
        "n_items",
        "revenue",
        "freight",
        "payment_type",
        "installments",
        "delivery_days",
        "promised_days",
        "delay_days",
        "delay_bucket",
        "is_late",
        "review_score",
        "is_poor_review",
    ]
    return df[keep].reset_index(drop=True)


def write_db(order_facts: pd.DataFrame, frames: dict[str, pd.DataFrame]) -> None:
    config.ensure_dirs()
    if config.DB_PATH.exists():
        config.DB_PATH.unlink()

    con = sqlite3.connect(config.DB_PATH)
    try:
        order_facts.to_sql("order_facts", con, index=False)
        frames["order_items"].to_sql("order_items", con, index=False)
        con.execute("CREATE INDEX idx_facts_cust ON order_facts(customer_unique_id)")
        con.execute("CREATE INDEX idx_facts_month ON order_facts(purchase_month)")
        con.commit()
    finally:
        con.close()


def run() -> pd.DataFrame:
    if not raw_data_present():
        from src import generate_sample_data

        print("Raw Olist files not found in data/raw - generating sample data instead.")
        print("See README for the Kaggle download if you want the real numbers.")
        generate_sample_data.write_csvs()

    frames = read_raw()
    facts = build_order_facts(frames)
    write_db(facts, frames)
    print(f"Built {config.DB_PATH.name}: {len(facts):,} orders, "
          f"{facts['customer_unique_id'].nunique():,} customers")
    return facts


if __name__ == "__main__":
    run()
