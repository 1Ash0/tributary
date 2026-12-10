-- Contact details of the most recent customer_id per customer_unique_id. The customer_id tiebreak makes
-- the pick deterministic: 290 (customer_unique_id, purchase_ts) pairs repeat.
with ranked as (
    select
        d.customer_unique_id,
        first_value(d.full_name) over w as full_name,
        first_value(d.email) over w     as email,
        first_value(d.phone) over w     as phone,
        max(f.purchase_ts) over (partition by d.customer_unique_id) as last_order_ts
    from {{ ref('dim_customers') }} d
    join {{ ref('fct_orders') }} f on f.customer_id = d.customer_id
    window w as (partition by d.customer_unique_id order by f.purchase_ts desc, d.customer_id desc)
)
select distinct customer_unique_id, full_name, email, phone, last_order_ts
from ranked
