-- estate_category_merge.merge_category_daily (SQLExecuteQueryOperator). Maintains mart.category_daily with a
-- MERGE (annotation edge case). Postgres 16 has no WHEN NOT MATCHED BY SOURCE, so keys that left the source
-- are deleted by a separate statement first. GMV and items over counted orders (D3).
create table if not exists mart.category_daily (
    day date not null,
    category_en text not null,
    gmv numeric(14, 2),
    items bigint,
    primary key (day, category_en)
);
delete from mart.category_daily t
where not exists (
    select 1
    from mart.fct_order_items i
    join mart.fct_orders o on o.order_id = i.order_id
    where o.counts_for_gmv = 1 and cast(o.purchase_ts as date) = t.day and i.category_en = t.category_en
);
merge into mart.category_daily t
using (
    select cast(o.purchase_ts as date) as day, i.category_en, sum(i.price) as gmv, count(i.order_item_id) as items
    from mart.fct_order_items i
    join mart.fct_orders o on o.order_id = i.order_id
    where o.counts_for_gmv = 1
    group by 1, 2
) s
on t.day = s.day and t.category_en = s.category_en
when matched and (t.gmv, t.items) is distinct from (s.gmv, s.items) then
    update set gmv = s.gmv, items = s.items
when not matched then
    insert (day, category_en, gmv, items) values (s.day, s.category_en, s.gmv, s.items);
