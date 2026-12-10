-- Renames the misspelled source columns (lenght); values unchanged.
select
    product_id,
    product_category_name      as category_name,
    product_name_lenght        as name_length,
    product_description_lenght as description_length,
    product_weight_g           as weight_g
from {{ source('raw', 'products') }}
