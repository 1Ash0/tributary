-- Grouped by order purchase month, except repeat_purchase_rate, which is grouped by the customer's first
-- counted purchase month (cohort, D6). Definitions match estate/spec/metrics.yaml.
with by_order_month as (
    select
        date_trunc('month', purchase_ts) as month,
        sum(items_value) filter (where counts_for_gmv = 1) as gmv,
        count(order_id) as orders,
        sum(items_value) filter (where counts_for_gmv = 1 and item_count > 0)
            / nullif(count(order_id) filter (where counts_for_gmv = 1 and item_count > 0), 0) as aov,
        avg(is_late) filter (where counts_for_gmv = 1) as late_delivery_rate
    from {{ ref('fct_orders') }}
    group by 1
),
cohorts as (
    select
        date_trunc('month', first_purchase_ts) as month,
        avg(case when is_repeat then 1.0 else 0.0 end) as repeat_purchase_rate
    from {{ ref('customer_orders') }}
    group by 1
),
reviews_by_month as (
    select date_trunc('month', f.purchase_ts) as month, avg(r.review_score) as avg_review_score
    from {{ ref('reviews') }} r
    join {{ ref('fct_orders') }} f on f.order_id = r.order_id
    group by 1
)
select
    b.month,
    b.gmv,
    b.orders,
    b.aov,
    b.late_delivery_rate,
    c.repeat_purchase_rate,
    r.avg_review_score
from by_order_month b
left join cohorts c on c.month = b.month
left join reviews_by_month r on r.month = b.month
