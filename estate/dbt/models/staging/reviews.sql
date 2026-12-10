select
    review_id,
    order_id,
    cast(review_score as smallint)          as review_score,
    review_comment_message,
    cast(review_creation_date as timestamp) as review_created_ts
from {{ source('raw', 'order_reviews') }}
