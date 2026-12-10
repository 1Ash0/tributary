select
    order_id,
    customer_id,
    order_status,
    cast(order_purchase_timestamp as timestamp)      as purchase_ts,
    cast(order_approved_at as timestamp)             as approved_ts,
    cast(order_delivered_carrier_date as timestamp)  as delivered_carrier_ts,
    cast(order_delivered_customer_date as timestamp) as delivered_customer_ts,
    cast(order_estimated_delivery_date as timestamp) as estimated_delivery_ts
from {{ source('raw', 'orders') }}
