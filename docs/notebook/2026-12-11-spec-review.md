# Estate spec review (M0 exit criterion 3), 2026-12-11

Reviewer: Claude Code. This is the review Asmit asked for in M0-review §3; **acceptance is still Asmit's** (ADR-006 stays `proposed` until then).
Gate debt: C1 needs G04 and G09, both open (logged in `docs/LEARNING.md`, ADR-011).
Method: read all six files in `estate/spec/`, then checked each doubt against `raw/olist` with DuckDB 2.0.1 (`.venvs/core-b`). Script: `docs/notebook/evidence/spec_review_checks.py raw/olist`; output: `spec_review_checks.out.txt` next to it. Raw files match the sha256 values in `sources.yaml`. Tier of these numbers: T2 (raw Olist, card complete).

## Numbers measured today
| Check | Result |
|---|---|
| `(review_id, order_id)` unique in reviews | yes, 0 duplicate groups (the declared key holds) |
| Estimated delivery dates with a time other than 00:00 | 0 (the estimate is a pure date) |
| Orders delivered after the estimate, timestamp compare | 7,827 of 96,476 with a delivery date (8.11%) |
| Same, date compare | 6,535 (6.77%) |
| Delivered on the estimated day itself (counted late only by the timestamp compare) | 1,292 |
| Canceled orders that still have a customer delivery date | 6 |
| `delivered` orders with no delivery date | 8 |
| Months with fewer than 30 orders | 2016-09 (4), 2016-12 (1), 2018-09 (16), 2018-10 (4); 2016-11 has none |
| `(customer_unique_id, purchase_ts)` pairs that repeat | 290 |
| Orders with more than one item from the same seller | 8,857 |
| Orders whose items span more than one seller | 1,278 |
| Items in canceled/unavailable orders | 549 items, price sum 97,242.96 |
| Unique customers / with more than one customer_id | 96,096 / 2,997 (3.1%, matches the metric note) |
| Mean review score: over reviews vs over per-order means | 4.0864 vs 4.0868 |

## Fixed in the spec today (mechanical defects, no design choice involved)
1. **Asset race, `pipelines.yaml`.** `estate_dbt_build` was scheduled on `pii_ready`, produced by `inject_sellers` only, so dbt could build `stg.customers` before `pii.customer_contacts` existed. Now two assets (`pii_customers_ready`, `pii_sellers_ready`) and the dbt Dag waits for both.
2. **Nondeterministic window, `models.yaml` `mart.customer_contact_list`.** `first_value(...) order by purchase_ts desc` had 290 ties, so the chosen contact (and therefore the truth for these PII columns) could change between runs. Added tiebreak `customer_id desc` and listed `mart.dim_customers.customer_id` as an input.

## Decisions for Asmit (each changes truth; my recommendation first)
D1. **`is_late`: timestamp or date compare?** Timestamp compare marks 1,292 same-day deliveries late (8.11% vs 6.77%). The estimate is a date, so *recommend date compare*: `cast(delivered as date) > estimated_date`.

D2. **Canceled orders in late rate.** 6 canceled orders have delivery dates and currently count. *Recommend* restricting late rate to `counts_for_gmv = 1`, consistent with the other KPIs. (8 `delivered` orders with no date stay excluded; record it as a known quirk.)

D3. **Glossary contradicts metrics: `mart.category_daily.gmv`.** It is `sum(price)` with no status filter, so it includes 549 canceled/unavailable items (97,242.96), yet the glossary links it to GMV. Either *add the `counts_for_gmv` filter (recommended)* or remove the glossary link. As written, the truth manifest itself would carry a lie.

D4. **Review metric vs its owner column.** `metrics.yaml` defines review score as the average over reviews; `mart.monthly_kpis.avg_review_score` is built from `fct_orders.avg_review_score`, an average of per-order averages. They differ (4.0864 vs 4.0868 overall; more per month). *Recommend* building the monthly column from `stg.reviews` joined to the order month, so the owner column equals the metric.

D5. **Fan-out in `mart.seller_performance`.** `avg_review_score` and `late_delivery_rate` average order-level values over item rows, so an order with three items from one seller counts three times (8,857 orders are affected). *Recommend* computing them over distinct `(seller_id, order_id)`. Also say which seller an order's lateness belongs to when 1,278 orders span several sellers (recommend: every seller in the order gets it).

D6. **`repeat_purchase_rate` has no month.** `monthly_kpis` has grain `month`, but `customer_orders` has no month column, so the per-month value is undefined. Options: (a) cohort by first purchase month (*recommended*), (b) a single all-time value repeated on every row (bad), (c) drop it from `monthly_kpis` and keep it only as a metric.

D7. **`mart.kpi_snapshot_log` is undefined and has two unordered writers.** It is not in `models.yaml` (no columns, so no truth), and `snapshot_kpis` (drop, create, insert) and `log_row_counts` (insert) write it with no edge, so the drop can erase the other task's rows depending on timing. *Recommend* splitting it: `mart.kpi_snapshot` (from `snapshot_kpis`, multi-statement test) and `ops.row_count_log` (from `log_row_counts`, parameterized-insert test), both defined in `models.yaml`.

D8. **Sparse edge months.** `monthly_kpis` will contain 2016-09, 2016-12, 2018-09 and 2018-10 with 1 to 16 orders, and no 2016-11 row. *Recommend* keeping them in the table (real data) but marking them in the data card and excluding them from any chart or headline claim.

## Generator notes (not decisions; for M1)
- `pii.yaml` asks for `unique: true` emails on 99,441 rows. Plain Faker `email` will collide; the generator needs a deterministic de-duplication (sort by id, then retry with a counter), and DQ11 must check the result is identical across two processes.
- "One value per id for a given seed" holds only if rows are generated in a fixed order. Sort by key before generating.
- Metric SQL in `metrics.yaml` is written as whole-table SQL; the monthly columns need their own SQL written out, or D4/D6 class mismatches will come back.

## Applied 2026-12-11 (Asmit: "Yes, all recommended")
All eight recommendations are now in the spec; each changed column carries a `decision: "Dn 2026-12-11 ..."` note.
- D1 `fct_orders.is_late` compares dates. D2 late rate (metric and `monthly_kpis`) counts only `counts_for_gmv = 1`. D3 `category_daily` filters to counted orders. D4 `monthly_kpis.avg_review_score` comes from `stg.reviews`. D5 seller averages are over distinct (seller, order). D6 repeat rate is a first-purchase cohort. D7 `mart.kpi_snapshot` and `ops.row_count_log` are defined in `models.yaml` (new schema `ops`) and each has one writer. D8 sparse months are recorded in `sources.yaml` known quirks and the Olist card.
- One more defect found by the new check: `stg.category_translation` declared grain `category_name`, which is not a column; now `product_category_name`.
- Reference check: `docs/notebook/evidence/spec_reference_check.py` (output `spec_reference_check.out.txt`): 18 models, 117 columns, 7 Dags, 16 tasks, 4 assets, PASS. Negative tests on broken copies (a misspelled input, a missing schedule asset, two writers on one table) each FAIL as expected.
- What the check does not cover: whether the SQL the generator writes matches these derivations (that is DQ8, M1), and whether the numbers are right (only the data checks above).

## What closes M0
Asmit answers D1 to D8 (a one-word "recommended" per item is enough), plus the three items from M0-review §3: (a) the metric definitions, (b) anything unrealistic in `models.yaml`, (c) the PII plan (pt_BR, seed 20260101). Then I apply the answers, re-run the reference check, and ADR-006 can be accepted. ADR-009 (novelty) also needs a yes. ADR-010 (Groq) does not block M0 or M1.
