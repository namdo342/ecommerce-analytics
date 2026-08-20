"""Inspect the raw CSVs before trusting them.

Run this the first time real data lands in data/raw/. It answers the questions
worth asking about any new export: are the files the ones expected, do the
columns match, how much is missing, and are there rows that break assumptions
the analysis makes.

    python -m src.validate_raw

Exits 1 if something would break the pipeline, 0 if the only findings are
quirks worth knowing about. Quirks are normal - the Olist export has several
and none of them are fatal.
"""

from __future__ import annotations

import sys

import pandas as pd

from src import config

EXPECTED_COLUMNS = {
    "customers": {
        "customer_id",
        "customer_unique_id",
        "customer_zip_code_prefix",
        "customer_city",
        "customer_state",
    },
    "orders": {
        "order_id",
        "customer_id",
        "order_status",
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    },
    "order_items": {
        "order_id",
        "order_item_id",
        "product_id",
        "seller_id",
        "shipping_limit_date",
        "price",
        "freight_value",
    },
    "order_payments": {
        "order_id",
        "payment_sequential",
        "payment_type",
        "payment_installments",
        "payment_value",
    },
    "order_reviews": {
        "review_id",
        "order_id",
        "review_score",
        "review_comment_title",
        "review_comment_message",
        "review_creation_date",
        "review_answer_timestamp",
    },
}


class Report:
    def __init__(self) -> None:
        self.blockers: list[str] = []
        self.quirks: list[str] = []

    def block(self, msg: str) -> None:
        self.blockers.append(msg)

    def quirk(self, msg: str) -> None:
        self.quirks.append(msg)


def check_files(rep: Report) -> dict[str, pd.DataFrame] | None:
    missing = [f for f in config.REQUIRED_TABLES.values() if not (config.RAW_DIR / f).exists()]
    if missing:
        rep.block(f"Missing files in {config.RAW_DIR}: {', '.join(missing)}")
        return None

    frames = {}
    for table, filename in config.REQUIRED_TABLES.items():
        try:
            frames[table] = pd.read_csv(config.RAW_DIR / filename)
        except Exception as exc:
            rep.block(f"Could not read {filename}: {exc}")
            return None
    return frames


def check_columns(frames: dict[str, pd.DataFrame], rep: Report) -> None:
    for table, expected in EXPECTED_COLUMNS.items():
        actual = set(frames[table].columns)
        missing = expected - actual
        if missing:
            rep.block(f"{table}: missing column(s) {sorted(missing)}")
        extra = actual - expected
        if extra:
            rep.quirk(f"{table}: unexpected extra column(s) {sorted(extra)} (ignored)")


def check_keys(frames: dict[str, pd.DataFrame], rep: Report) -> None:
    orders, customers = frames["orders"], frames["customers"]

    if not orders["order_id"].is_unique:
        rep.block("orders.order_id is not unique - the fact table grain would break")

    if not customers["customer_id"].is_unique:
        rep.block("customers.customer_id is not unique - the join would fan out")

    orphans = (~orders["customer_id"].isin(set(customers["customer_id"]))).sum()
    if orphans:
        rep.quirk(f"{orphans:,} orders have a customer_id absent from customers")

    dup_reviews = frames["order_reviews"]["order_id"].duplicated().sum()
    if dup_reviews:
        rep.quirk(
            f"{dup_reviews:,} duplicate order_id in order_reviews "
            "(pipeline keeps the earliest by creation date)"
        )


def check_dates(frames: dict[str, pd.DataFrame], rep: Report) -> None:
    orders = frames["orders"].copy()
    date_cols = (
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    )
    for col in date_cols:
        before = orders[col].notna().sum()
        orders[col] = pd.to_datetime(orders[col], errors="coerce", format="mixed")
        lost = before - orders[col].notna().sum()
        if lost:
            rep.quirk(f"orders.{col}: {lost:,} value(s) are not parseable dates")

    span = orders["order_purchase_timestamp"].agg(["min", "max"])
    print(f"  purchase window        {span['min'].date()} to {span['max'].date()}")

    delivered_status = orders["order_status"].eq("delivered")
    no_date = delivered_status & orders["order_delivered_customer_date"].isna()
    if no_date.any():
        rep.quirk(
            f"{no_date.sum():,} orders marked delivered have no delivery date "
            "(excluded from the delay analysis)"
        )

    backwards = (
        orders["order_delivered_customer_date"] < orders["order_purchase_timestamp"]
    ).sum()
    if backwards:
        rep.quirk(f"{backwards:,} orders delivered before they were purchased (data error)")


def check_volumes(frames: dict[str, pd.DataFrame], rep: Report) -> None:
    orders = frames["orders"]
    customers = frames["customers"]

    n_orders = len(orders)
    n_customers = customers["customer_unique_id"].nunique()
    repeat = 100 * (customers.groupby("customer_unique_id").size() > 1).mean()

    print(f"  orders                 {n_orders:,}")
    print(f"  unique customers       {n_customers:,}")
    print(f"  repeat customers       {repeat:.1f}%")
    print(f"  order_items rows       {len(frames['order_items']):,}")
    print(f"  reviews                {len(frames['order_reviews']):,}")

    if n_orders < 1000:
        rep.quirk(f"only {n_orders:,} orders - cohort cells will be thin")

    review_cover = 100 * frames["order_reviews"]["order_id"].nunique() / n_orders
    print(f"  orders with a review   {review_cover:.1f}%")
    if review_cover < 50:
        rep.quirk(
            f"only {review_cover:.0f}% of orders carry a review - "
            "non-response is unlikely to be random"
        )


def main() -> int:
    rep = Report()
    print(f"Checking {config.RAW_DIR}\n")

    frames = check_files(rep)
    if frames is None:
        _print_report(rep)
        return 1

    check_columns(frames, rep)
    check_keys(frames, rep)
    if not rep.blockers:
        check_volumes(frames, rep)
        check_dates(frames, rep)

    return _print_report(rep)


def _print_report(rep: Report) -> int:
    print()
    if rep.blockers:
        print("BLOCKERS - the pipeline will not run:")
        for msg in rep.blockers:
            print(f"  x {msg}")
    if rep.quirks:
        print("Quirks - expected, handled, worth knowing:")
        for msg in rep.quirks:
            print(f"  ! {msg}")
    if not rep.blockers and not rep.quirks:
        print("Clean. No issues found.")
    elif not rep.blockers:
        print("\nNo blockers. Safe to run: python run_pipeline.py --rebuild")

    return 1 if rep.blockers else 0


if __name__ == "__main__":
    sys.exit(main())
