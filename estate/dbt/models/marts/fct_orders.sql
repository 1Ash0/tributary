with items as (
    select order_id, count(order_item_id) as item_count, sum(price) as items_value, sum(freight_value) as freight_total
    from {{ ref('order_items') }}
    group by order_id
),
pays as (
    select order_id, sum(payment_value) as payment_total
    from {{ ref('payments') }}
    group by order_id
),
revs as (
    select order_id, avg(review_score) as avg_review_score
    from {{ ref('reviews') }}
    group by order_id
)
select
    o.order_id,
    o.customer_id,
    c.customer_unique_id,
    o.order_status,
    o.purchase_ts,
    o.delivered_customer_ts,
    o.estimated_delivery_ts,
    coalesce(items.item_count, 0) as item_count,  -- an order with no items has 0 items (775 orders)
    items.items_value,
    items.freight_total,
    pays.payment_total,
    revs.avg_review_score,
    cast(o.delivered_customer_ts as date) - cast(o.purchase_ts as date) as delivery_days,
    case
        when cast(o.delivered_customer_ts as date) > cast(o.estimated_delivery_ts as date) then 1
        when o.delivered_customer_ts is not null then 0
    end as is_late,
    case when o.order_status in ('canceled', 'unavailable') then 0 else 1 end as counts_for_gmv
from {{ ref('orders') }} o
left join {{ ref('customers') }} c on c.customer_id = o.customer_id
left join items on items.order_id = o.order_id
left join pays on pays.order_id = o.order_id
left join revs on revs.order_id = o.order_id
