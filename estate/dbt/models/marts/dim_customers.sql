select
    customer_id,
    customer_unique_id,
    city,
    state,
    full_name,
    email,
    phone
from {{ ref('customers') }}
