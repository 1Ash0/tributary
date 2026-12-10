select
    i.order_id,
    i.order_item_id,
    i.product_id,
    i.seller_id,
    o.order_status,
    i.price,
    i.freight_value,
    coalesce(t.product_category_name_english, p.category_name, 'unknown') as category_en
from {{ ref('order_items') }} i
join {{ ref('orders') }} o using (order_id)
left join {{ ref('products') }} p using (product_id)
left join {{ ref('category_translation') }} t on t.product_category_name = p.category_name
