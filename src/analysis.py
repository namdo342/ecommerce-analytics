"""Run the SQL files and derive the headline numbers.

Anything expressible in SQL lives in sql/. This module only handles the
parameter binding, the pivot for the cohort triangle, and the impact estimate,
which needs an assumption that does not belong in a query.
"""

from __future__ import annotations

import sqlite3

import pandas as pd

from src import config


def _connect() -> sqlite3.Connection:
    if not config.DB_PATH.exists():
        raise FileNotFoundError(
            f"{config.DB_PATH} not found. Run `python run_pipeline.py` first."
        )
    return sqlite3.connect(config.DB_PATH)


def run_sql(filename: str, params: dict | None = None) -> pd.DataFrame:
    query = (config.SQL_DIR / filename).read_text()
    con = _connect()
    try:
        return pd.read_sql_query(query, con, params=params or {})
    finally:
        con.close()


def order_facts() -> pd.DataFrame:
    """The full fact table, for export to Power BI."""
    con = _connect()
    try:
        return pd.read_sql_query("SELECT * FROM order_facts", con)
    finally:
        con.close()


def funnel() -> pd.DataFrame:
    return run_sql("01_fulfilment_funnel.sql")


def cohorts() -> pd.DataFrame:
    return run_sql("02_cohort_retention.sql", {"horizon": config.COHORT_HORIZON_MONTHS})


def cohort_triangle(cohort_df: pd.DataFrame, value: str = "retention_pct") -> pd.DataFrame:
    """Pivot the long cohort table into the familiar triangle."""
    return cohort_df.pivot(
        index="cohort_month", columns="months_since_first", values=value
    ).sort_index()


def rfm() -> pd.DataFrame:
    return run_sql("03_rfm_segmentation.sql", {"bins": config.RFM_BINS})


def rfm_summary(rfm_df: pd.DataFrame) -> pd.DataFrame:
    out = (
        rfm_df.groupby("segment")
        .agg(
            customers=("customer_unique_id", "count"),
            avg_frequency=("frequency", "mean"),
            avg_monetary=("monetary", "mean"),
            total_revenue=("monetary", "sum"),
            avg_review=("avg_review", "mean"),
        )
        .reset_index()
    )
    out["pct_of_customers"] = 100 * out["customers"] / out["customers"].sum()
    out["pct_of_revenue"] = 100 * out["total_revenue"] / out["total_revenue"].sum()
    return out.sort_values("total_revenue", ascending=False).round(2)


def delivery_vs_review() -> pd.DataFrame:
    return run_sql("04_delivery_vs_review.sql")


def state_delivery() -> pd.DataFrame:
    """Delivery performance by state. Feeds the map page in Power BI.

    promise_buffer_days is the slack built into the estimate shown at
    checkout. It turns out to track the late rate more closely than raw
    delivery speed does: a slow lane with a generous buffer misses its date
    less often than a faster lane with a thin one.
    """
    query = """
        SELECT
            customer_state                                   AS state,
            COUNT(*)                                         AS orders,
            ROUND(AVG(delivery_days), 2)                     AS avg_delivery_days,
            ROUND(AVG(promised_days), 2)                     AS avg_promised_days,
            ROUND(AVG(promised_days) - AVG(delivery_days), 2) AS promise_buffer_days,
            ROUND(100.0 * AVG(is_late), 2)                    AS late_rate_pct,
            ROUND(AVG(review_score), 3)                      AS avg_review,
            ROUND(100.0 * AVG(is_poor_review), 2)            AS poor_review_pct,
            ROUND(SUM(revenue), 2)                           AS revenue
        FROM order_facts
        WHERE is_delivered = 1 AND delay_days IS NOT NULL
        GROUP BY customer_state
        HAVING COUNT(*) >= 30
        ORDER BY late_rate_pct DESC
    """
    con = _connect()
    try:
        return pd.read_sql_query(query, con)
    finally:
        con.close()


def monthly_kpis() -> pd.DataFrame:
    query = """
        SELECT
            purchase_month                                    AS month,
            COUNT(*)                                          AS orders,
            COUNT(DISTINCT customer_unique_id)                AS customers,
            ROUND(SUM(revenue), 2)                            AS revenue,
            ROUND(AVG(revenue), 2)                            AS avg_order_value,
            ROUND(100.0 * AVG(is_late), 2)                     AS late_rate_pct,
            ROUND(AVG(review_score), 3)                       AS avg_review,
            ROUND(100.0 * SUM(CASE WHEN order_seq > 1 THEN 1 ELSE 0 END) / COUNT(*), 2)
                                                              AS repeat_order_pct
        FROM order_facts
        GROUP BY purchase_month
        ORDER BY purchase_month
    """
    con = _connect()
    try:
        return pd.read_sql_query(query, con)
    finally:
        con.close()


def late_delivery_impact(delay_df: pd.DataFrame) -> dict:
    """Size the prize from cutting the late-delivery rate.

    The chain of reasoning, so it can be argued with:

      1. Late orders produce poor reviews at a higher rate than on-time ones.
      2. Take that gap as the excess attributable to lateness. This is
         observational, so treat it as an upper bound rather than a causal
         effect - late orders differ from on-time ones in other ways too.
      3. Assume a share of customers who leave a poor review do not come back.
         That share is an assumption, not a measurement. It is exposed as a
         parameter so a reader can move it and see the answer move.
      4. Value a lost customer at the average revenue per delivered order.

    Returns the components as well as the total, because a single number
    with no visible arithmetic behind it is not worth much.
    """
    on_time_mask = delay_df["delay_bucket"].isin(config.ON_TIME_BUCKETS)
    on_time = delay_df[on_time_mask]
    late = delay_df[~on_time_mask]

    if on_time.empty or late.empty:
        raise ValueError("Could not split delay buckets into on-time and late.")

    def weighted(frame: pd.DataFrame, col: str) -> float:
        return float((frame[col] * frame["orders"]).sum() / frame["orders"].sum())

    on_time_poor = weighted(on_time, "poor_review_pct")
    late_poor = weighted(late, "poor_review_pct")

    late_orders = int(late["orders"].sum())
    total_orders = int(delay_df["orders"].sum())
    avg_order_value = weighted(delay_df, "avg_order_value")

    excess_poor_pp = late_poor - on_time_poor
    excess_poor_reviews = late_orders * excess_poor_pp / 100

    # Assumption. Move it and the headline moves with it.
    churn_after_poor_review = 0.30
    lost_customers = excess_poor_reviews * churn_after_poor_review

    # If lateness were halved, half the excess goes away.
    recoverable = lost_customers * 0.5

    return {
        "total_orders": total_orders,
        "late_orders": late_orders,
        "late_rate_pct": round(100 * late_orders / total_orders, 2),
        "on_time_poor_review_pct": round(on_time_poor, 2),
        "late_poor_review_pct": round(late_poor, 2),
        "excess_poor_review_pp": round(excess_poor_pp, 2),
        "excess_poor_reviews": round(excess_poor_reviews),
        "churn_assumption": churn_after_poor_review,
        "avg_order_value": round(avg_order_value, 2),
        "revenue_at_risk": round(lost_customers * avg_order_value, 2),
        "recoverable_if_late_rate_halved": round(recoverable * avg_order_value, 2),
    }
