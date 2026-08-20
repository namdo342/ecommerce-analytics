-- RFM scoring at customer grain.
--
-- Recency uses days_to_snapshot, computed in the transform step against the
-- last purchase date in the dataset rather than against today. The Olist
-- export stops in 2018, so anchoring on the current date would push every
-- customer into the worst recency bucket and destroy the segmentation.
--
-- Note on R: NTILE is ascending, so a small days_since_last (good) lands in
-- tile 1. The score is flipped to 6 - tile so that 5 always means "best" on
-- all three dimensions.

WITH customer_base AS (
    SELECT
        f.customer_unique_id,
        MAX(f.purchase_date)     AS last_purchase,
        MIN(f.days_to_snapshot) AS days_since_last,
        COUNT(*)                AS frequency,
        SUM(f.revenue)        AS monetary,
        AVG(f.review_score)   AS avg_review,
        MAX(f.customer_state) AS state
    FROM order_facts f
    WHERE f.is_delivered = 1
    GROUP BY f.customer_unique_id
),

scored AS (
    SELECT
        *,
        6 - NTILE(:bins) OVER (ORDER BY days_since_last)      AS r_score,
        NTILE(:bins) OVER (ORDER BY frequency, monetary)      AS f_score,
        NTILE(:bins) OVER (ORDER BY monetary)                 AS m_score
    FROM customer_base
)

SELECT
    customer_unique_id,
    state,
    last_purchase,
    days_since_last,
    frequency,
    ROUND(monetary, 2) AS monetary,
    ROUND(avg_review, 2) AS avg_review,
    r_score,
    f_score,
    m_score,
    r_score + f_score + m_score AS rfm_total,
    CASE
        WHEN r_score >= 4 AND f_score >= 4                 THEN 'Champions'
        WHEN r_score >= 3 AND f_score >= 3                 THEN 'Loyal'
        WHEN r_score >= 4 AND f_score <= 2                 THEN 'New / promising'
        WHEN r_score <= 2 AND f_score >= 4                 THEN 'At risk'
        WHEN r_score <= 2 AND m_score >= 4                 THEN 'Big spender lapsing'
        WHEN r_score <= 2                                  THEN 'Hibernating'
        ELSE 'Needs attention'
    END AS segment
FROM scored
ORDER BY rfm_total DESC, monetary DESC;
