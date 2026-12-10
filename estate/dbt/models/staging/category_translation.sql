-- SELECT * on purpose: an annotation edge case (models.yaml constructs: select_star).
select * from {{ source('raw', 'category_translation') }}
