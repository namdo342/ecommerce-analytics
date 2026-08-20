-- Fulfilment funnel: where orders stop between checkout and the doorstep.
--
-- Stages come from timestamps, not from order_status. order_status only says
-- where an order ended up; a populated order_approved_at is proof the step
-- happened. Orders that skip a stage but reach a later one would be a data
-- quality flag, so the counts are cumulative-by-stage rather than exclusive.

WITH stage_counts AS (
    SELECT 1 AS stage_no, 'Order placed'      AS stage, COUNT(*) AS orders FROM order_facts
    UNION ALL
    SELECT 2, 'Payment approved', SUM(reached_approved)  FROM order_facts
    UNION ALL
    SELECT 3, 'Handed to carrier', SUM(reached_shipped)  FROM order_facts
    UNION ALL
    SELECT 4, 'Delivered',         SUM(reached_delivered) FROM order_facts
),

with_previous AS (
    SELECT
        stage_no,
        stage,
        orders,
        LAG(orders) OVER (ORDER BY stage_no) AS prev_orders,
        FIRST_VALUE(orders) OVER (ORDER BY stage_no
            ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS top_orders
    FROM stage_counts
)

SELECT
    stage_no,
    stage,
    orders,
    prev_orders - orders                                     AS dropped_here,
    ROUND(100.0 * orders / top_orders, 2)                    AS pct_of_all_orders,
    ROUND(100.0 * orders / prev_orders, 2)                   AS step_conversion_pct
FROM with_previous
ORDER BY stage_no;
