select
    c.customer_id,
    c.customer_unique_id,
    c.customer_zip_code_prefix as zip_prefix,
    c.customer_city            as city,
    c.customer_state           as state,
    p.full_name,
    p.email,
    p.phone,
    p.street_address
from {{ source('raw', 'customers') }} c
left join {{ source('pii', 'customer_contacts') }} p on p.customer_id = c.customer_id
