"""Run the whole thing: build the database, run the analyses, write outputs.

    python run_pipeline.py                 # full run
    python run_pipeline.py --skip-figures  # data and exports only
    python run_pipeline.py --rebuild       # force a fresh database
"""

from __future__ import annotations

import argparse
import json

import pandas as pd

from src import analysis, build_db, config, figures


def export_for_powerbi(tables: dict[str, pd.DataFrame]) -> None:
    """Flat CSVs for Power BI to pick up.

    Power BI reads the folder, not the SQLite file, so the modelling layer
    stays in this repo and the report only handles presentation. Swapping
    SQLite for a warehouse later means changing build_db.py and nothing else.
    """
    config.ensure_dirs()
    for name, df in tables.items():
        df.to_csv(config.BI_DIR / f"{name}.csv", index=False)
    print(f"Wrote {len(tables)} CSVs to {config.BI_DIR}")


def print_findings(impact: dict, delay_df: pd.DataFrame, rfm_sum: pd.DataFrame,
                   cohort_df: pd.DataFrame) -> None:
    line = "-" * 68
    print(f"\n{line}\nHEADLINE FINDINGS\n{line}")

    print(f"\n1. Late delivery and review scores")
    print(f"   Late orders:              {impact['late_orders']:,} "
          f"({impact['late_rate_pct']}% of delivered orders)")
    print(f"   Poor reviews, on time:    {impact['on_time_poor_review_pct']}%")
    print(f"   Poor reviews, late:       {impact['late_poor_review_pct']}%")
    print(f"   Gap:                      {impact['excess_poor_review_pp']} pp")

    print(f"\n2. Sizing the prize (assumption: {impact['churn_assumption']:.0%} of poor "
          f"reviewers do not return)")
    print(f"   Revenue at risk:          {impact['revenue_at_risk']:,.0f}")
    print(f"   If late rate halved:      {impact['recoverable_if_late_rate_halved']:,.0f} recovered")

    # Weighted by cohort size. Olist's first cohorts contain a handful of
    # customers each, and an unweighted mean lets a 1-customer cohort count
    # as much as a 7,000-customer one.
    m1_rows = cohort_df[cohort_df["months_since_first"] == 1]
    m1 = 100 * m1_rows["active_customers"].sum() / m1_rows["cohort_size"].sum()
    print(f"\n3. Repeat purchase")
    print(f"   Mean month-1 repeat rate: {m1:.1f}%")
    print(f"   This is an acquisition business, not a retention business.")

    top = rfm_sum.iloc[0]
    print(f"\n4. Concentration")
    print(f"   '{top['segment']}' = {top['pct_of_customers']}% of customers "
          f"but {top['pct_of_revenue']}% of revenue")
    print(line)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-figures", action="store_true")
    parser.add_argument("--rebuild", action="store_true",
                        help="delete the database and rebuild from data/raw")
    args = parser.parse_args()

    if args.rebuild and config.DB_PATH.exists():
        config.DB_PATH.unlink()

    build_db.run()

    funnel_df = analysis.funnel()
    cohort_df = analysis.cohorts()
    triangle = analysis.cohort_triangle(cohort_df)
    rfm_df = analysis.rfm()
    rfm_sum = analysis.rfm_summary(rfm_df)
    delay_df = analysis.delivery_vs_review()
    state_df = analysis.state_delivery()
    kpi_df = analysis.monthly_kpis()

    impact = analysis.late_delivery_impact(delay_df)
    (config.BI_DIR / "impact_estimate.json").parent.mkdir(parents=True, exist_ok=True)
    with open(config.BI_DIR / "impact_estimate.json", "w") as fh:
        json.dump(impact, fh, indent=2)

    export_for_powerbi(
        {
            "fct_orders": analysis.order_facts(),
            "funnel": funnel_df,
            "cohort_retention": cohort_df,
            "rfm_customers": rfm_df,
            "rfm_summary": rfm_sum,
            "delivery_vs_review": delay_df,
            "state_delivery": state_df,
            "monthly_kpis": kpi_df,
        }
    )

    if not args.skip_figures:
        figures.build_all(funnel_df, delay_df, triangle, rfm_sum, state_df)

    print_findings(impact, delay_df, rfm_sum, cohort_df)


if __name__ == "__main__":
    main()
