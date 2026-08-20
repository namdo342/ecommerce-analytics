-- Does late delivery cost you reviews, and how much?
--
-- Restricted to delivered orders with a review attached. Orders that never
-- arrived are excluded on purpose: they have no delay to measure, and mixing
-- them in would confound "arrived late" with "never arrived".
--
-- Caveat worth stating out loud: this is observational. Late orders differ
-- from on-time ones in ways beyond timing (further away, heavier, different
-- sellers), so the gap in review scores is an upper bound on the causal
-- effect of lateness alone. See the state-level cut in the README.

WITH delivered_reviewed AS (
    SELECT *
    FROM order_facts
    WHERE is_delivered = 1
      AND review_score IS NOT NULL
      AND delay_days IS NOT NULL
),

by_bucket AS (
    SELECT
        delay_bucket,
        MIN(delay_days)                   AS min_delay,
        COUNT(*)                          AS orders,
        ROUND(AVG(review_score), 3)       AS avg_review,
        ROUND(AVG(is_poor_review), 4)     AS poor_review_rate,
        ROUND(AVG(revenue), 2)            AS avg_order_value,
        ROUND(SUM(revenue), 2)            AS revenue
    FROM delivered_reviewed
    GROUP BY delay_bucket
)

SELECT
    delay_bucket,
    orders,
    ROUND(100.0 * orders / SUM(orders) OVER (), 2)          AS pct_of_orders,
    avg_review,
    ROUND(100.0 * poor_review_rate, 2)                      AS poor_review_pct,
    avg_order_value,
    revenue,
    -- Baseline is the on-time band. Everything is expressed as a lift on it
    -- so the reader does not have to do the subtraction themselves.
    ROUND(100.0 * (poor_review_rate - MIN(CASE WHEN delay_bucket = 'On time'
                                               THEN poor_review_rate END) OVER ()), 2)
                                                            AS poor_review_pp_vs_ontime
FROM by_bucket
ORDER BY min_delay;
