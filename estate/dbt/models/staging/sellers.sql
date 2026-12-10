select
    s.seller_id,
    s.seller_zip_code_prefix as zip_prefix,
    s.seller_city            as city,
    s.seller_state           as state,
    p.company_name,
    p.contact_email,
    p.contact_phone
from {{ source('raw', 'sellers') }} s
left join {{ source('pii', 'seller_contacts') }} p on p.seller_id = s.seller_id
