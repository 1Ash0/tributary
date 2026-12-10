-- estate_category_merge.snapshot_kpis (SQLExecuteQueryOperator with a LIST of statements; multi-statement-sql).
drop table if exists mart.kpi_snapshot;
create table mart.kpi_snapshot (
    snapshot_ts timestamptz not null,
    month timestamp not null,
    gmv numeric,
    orders bigint,
    aov numeric,
    late_delivery_rate numeric,
    repeat_purchase_rate numeric,
    avg_review_score numeric,
    primary key (snapshot_ts, month)
);
insert into mart.kpi_snapshot (snapshot_ts, month, gmv, orders, aov, late_delivery_rate, repeat_purchase_rate, avg_review_score)
select now(), month, gmv, orders, aov, late_delivery_rate, repeat_purchase_rate, avg_review_score
from mart.monthly_kpis;
