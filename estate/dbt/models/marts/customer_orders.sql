-- The CTE is named fct_orders on purpose: it shadows the table name (annotation edge case, CTE shadowing).
with fct_orders as (
    select * from {{ ref('fct_orders') }} where counts_for_gmv = 1
)
select
    customer_unique_id,
    count(distinct order_id) as orders_count,
    min(purchase_ts)         as first_purchase_ts,
    max(purchase_ts)         as last_purchase_ts,
    case when count(distinct order_id) > 1 then true else false end as is_repeat
from fct_orders
group by customer_unique_id
