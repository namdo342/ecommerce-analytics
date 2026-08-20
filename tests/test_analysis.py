"""Checks on the metric logic.

The useful ones recompute a metric in pandas and assert it matches the SQL.
A test that just re-runs the query and checks it returned rows proves nothing;
these catch the failure that actually happens, which is a query that runs fine
and answers a slightly different question than intended.

Run with:  python -m pytest -q
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src import analysis, build_db, config


@pytest.fixture(scope="module")
def facts() -> pd.DataFrame:
    if not config.DB_PATH.exists():
        build_db.run()
    return analysis.order_facts()


def test_one_row_per_order(facts):
    assert facts["order_id"].is_unique, "order_facts must be at order grain"


def test_order_sequence_starts_at_one(facts):
    firsts = facts.groupby("customer_unique_id")["order_seq"].min()
    assert (firsts == 1).all()


def test_cohort_month_is_first_purchase(facts):
    """A customer's cohort must equal the month of their earliest order."""
    earliest = facts.groupby("customer_unique_id")["purchase_date"].min().str[:7]
    assigned = facts.groupby("customer_unique_id")["cohort_month"].first()
    pd.testing.assert_series_equal(earliest, assigned, check_names=False)


def test_months_since_first_non_negative(facts):
    assert (facts["months_since_first"] >= 0).all()


def test_delay_bucket_matches_delay_days(facts):
    """No order labelled late may have a delay of zero or less."""
    late = facts[facts["delay_bucket"].astype(str).str.contains("late", na=False)]
    assert (late["delay_days"] > 0).all()

    on_time = facts[facts["delay_bucket"].isin(config.ON_TIME_BUCKETS)]
    assert (on_time["delay_days"] <= 0).all()


def test_funnel_is_monotonically_decreasing():
    df = analysis.funnel()
    assert df["orders"].is_monotonic_decreasing, (
        "more orders reached a later stage than an earlier one - check the "
        "stage flags in build_db"
    )


def test_retention_month_zero_is_one_hundred_pct():
    df = analysis.cohorts()
    m0 = df[df["months_since_first"] == 0]
    assert np.allclose(m0["retention_pct"], 100.0)


def test_cohort_active_never_exceeds_cohort_size():
    df = analysis.cohorts()
    assert (df["active_customers"] <= df["cohort_size"]).all()


def test_retention_matches_pandas_recomputation(facts):
    """Independent recomputation of one cell of the retention triangle."""
    sql = analysis.cohorts()
    target = sql.iloc[len(sql) // 2]

    subset = facts[
        (facts["cohort_month"] == target["cohort_month"])
        & (facts["months_since_first"] == target["months_since_first"])
    ]
    expected_active = subset["customer_unique_id"].nunique()

    cohort_size = facts[
        (facts["cohort_month"] == target["cohort_month"])
        & (facts["months_since_first"] == 0)
    ]["customer_unique_id"].nunique()

    assert expected_active == target["active_customers"]
    assert round(100 * expected_active / cohort_size, 2) == pytest.approx(
        target["retention_pct"], abs=0.01
    )


def test_rfm_scores_in_range():
    df = analysis.rfm()
    for col in ("r_score", "f_score", "m_score"):
        assert df[col].between(1, config.RFM_BINS).all()


def test_recency_score_is_inverted():
    """Lower days_since_last must give a HIGHER r_score, not lower."""
    df = analysis.rfm()
    best = df[df["r_score"] == config.RFM_BINS]["days_since_last"].mean()
    worst = df[df["r_score"] == 1]["days_since_last"].mean()
    assert best < worst, "r_score is inverted - check the 6 - NTILE flip"


def test_every_customer_gets_exactly_one_segment():
    df = analysis.rfm()
    assert df["customer_unique_id"].is_unique
    assert df["segment"].notna().all()


def test_impact_estimate_components_are_consistent():
    delay_df = analysis.delivery_vs_review()
    impact = analysis.late_delivery_impact(delay_df)

    assert impact["late_orders"] < impact["total_orders"]
    assert impact["excess_poor_review_pp"] == pytest.approx(
        impact["late_poor_review_pct"] - impact["on_time_poor_review_pct"], abs=0.01
    )
    # Halving the late rate can only recover part of what is at risk.
    assert impact["recoverable_if_late_rate_halved"] < impact["revenue_at_risk"]


def test_delivery_analysis_excludes_undelivered(facts):
    df = analysis.delivery_vs_review()
    delivered_with_review = facts[
        (facts["is_delivered"] == 1)
        & facts["review_score"].notna()
        & facts["delay_days"].notna()
    ]
    assert df["orders"].sum() == len(delivered_with_review)
