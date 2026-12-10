-- GMV and items over counted orders (counts_for_gmv = 1). Review score and lateness: one vote per
-- (seller, order), D5; an order with several sellers gives each seller the order's values.
with counted_items as (
    select i.seller_id, i.order_id, i.order_item_id, i.price
    from {{ ref('fct_order_items') }} i
    join {{ ref('fct_orders') }} o on o.order_id = i.order_id
    where o.counts_for_gmv = 1
),
seller_orders as (
    select distinct ci.seller_id, ci.order_id, o.avg_review_score, o.is_late
    from counted_items ci
    join {{ ref('fct_orders') }} o on o.order_id = ci.order_id
),
by_items as (
    select seller_id, count(order_item_id) as items_sold, sum(price) as gmv
    from counted_items
    group by seller_id
),
by_orders as (
    select seller_id, avg(avg_review_score) as avg_review_score, avg(is_late) as late_delivery_rate
    from seller_orders
    group by seller_id
)
select
    s.seller_id,
    s.state as seller_state,
    bi.items_sold,
    bi.gmv,
    bo.avg_review_score,
    bo.late_delivery_rate,
    rank() over (partition by s.state order by bi.gmv desc nulls last) as state_gmv_rank
from {{ ref('sellers') }} s
left join by_items bi on bi.seller_id = s.seller_id
left join by_orders bo on bo.seller_id = s.seller_id
