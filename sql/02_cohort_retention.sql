-- Monthly acquisition cohorts and how many of each cohort come back.
--
-- Grain: one row per (cohort_month, months_since_first).
-- cohort_month is the month of a customer's FIRST order, so a customer stays
-- in the same cohort forever. months_since_first is calendar months elapsed,
-- computed in the transform step.
--
-- Denominator choice: cohort size at month 0, not surviving customers. That
-- makes the columns comparable across cohorts, which is the whole point of
-- the triangle. Using surviving customers would give conditional retention,
-- a different and much flatter-looking metric.

WITH cohort_size AS (
    SELECT
        cohort_month,
        COUNT(DISTINCT customer_unique_id) AS n_customers
    FROM order_facts
    WHERE months_since_first = 0
    GROUP BY cohort_month
),

activity AS (
    SELECT
        cohort_month,
        months_since_first,
        COUNT(DISTINCT customer_unique_id) AS active_customers,
        SUM(revenue)                       AS revenue
    FROM order_facts
    WHERE months_since_first <= :horizon
    GROUP BY cohort_month, months_since_first
)

SELECT
    a.cohort_month,
    a.months_since_first,
    c.n_customers                                          AS cohort_size,
    a.active_customers,
    ROUND(100.0 * a.active_customers / c.n_customers, 2)   AS retention_pct,
    ROUND(a.revenue, 2)                                    AS revenue,
    ROUND(a.revenue / c.n_customers, 2)                    AS revenue_per_cohort_customer,
    ROUND(SUM(a.revenue) OVER (
        PARTITION BY a.cohort_month
        ORDER BY a.months_since_first
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) / c.n_customers, 2)                                  AS cumulative_rev_per_customer
FROM activity a
JOIN cohort_size c ON c.cohort_month = a.cohort_month
ORDER BY a.cohort_month, a.months_since_first;
