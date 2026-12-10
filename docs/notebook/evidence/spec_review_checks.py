import duckdb, sys
d = sys.argv[1]
c = duckdb.connect()
def v(name, f): c.execute(f"create view {name} as select * from read_csv_auto('{d}/{f}', header=true)")
v("o","olist_orders_dataset.csv"); v("i","olist_order_items_dataset.csv"); v("r","olist_order_reviews_dataset.csv")
v("cu","olist_customers_dataset.csv"); v("p","olist_order_payments_dataset.csv")
q = {
 "reviews pk (review_id,order_id) dup groups": "select count(*) from (select review_id,order_id from r group by 1,2 having count(*)>1)",
 "delivered same calendar day as estimate, after midnight": "select count(*) from o where order_delivered_customer_date is not null and cast(order_delivered_customer_date as date)=cast(order_estimated_delivery_date as date) and order_delivered_customer_date>order_estimated_delivery_date",
 "late by timestamp compare": "select count(*) from o where order_delivered_customer_date>order_estimated_delivery_date",
 "late by date compare": "select count(*) from o where cast(order_delivered_customer_date as date)>cast(order_estimated_delivery_date as date)",
 "delivered orders with a delivery date": "select count(*) from o where order_delivered_customer_date is not null",
 "estimate has a non-midnight time": "select count(*) from o where cast(order_estimated_delivery_date as time)<>time '00:00:00'",
 "canceled/unavailable with delivery date": "select order_status,count(*) from o where order_status in ('canceled','unavailable') and order_delivered_customer_date is not null group by 1",
 "status delivered with null delivery date": "select count(*) from o where order_status='delivered' and order_delivered_customer_date is null",
 "orders per month (first/last 4)": "select strftime(order_purchase_timestamp,'%Y-%m') m,count(*) from o group by 1 order by 1",
 "purchase_ts ties within a customer_unique_id": "select count(*) from (select cu.customer_unique_id,o.order_purchase_timestamp from o join cu using(customer_id) group by 1,2 having count(*)>1)",
 "orders whose items span >1 seller": "select count(*) from (select order_id from i group by 1 having count(distinct seller_id)>1)",
 "orders with >1 item from the same seller": "select count(*) from (select order_id,seller_id from i group by 1,2 having count(*)>1)",
 "items in canceled/unavailable orders, and their price sum": "select count(*),round(sum(price),2) from i join o using(order_id) where order_status in ('canceled','unavailable')",
 "unique customers / with >1 customer_id": "select count(distinct customer_unique_id),(select count(*) from (select customer_unique_id from cu group by 1 having count(*)>1)) from cu",
 "avg over reviews vs avg of per-order averages": "select round(avg(review_score),4),(select round(avg(s),4) from (select avg(review_score) s from r group by order_id)) from r",
}
for k,s in q.items():
    rows = c.execute(s).fetchall()
    if len(rows)>8: rows = rows[:4]+[('...',)]+rows[-4:]
    print(f"{k}: {rows}")
