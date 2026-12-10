# Annotation guidelines (T1)

Status: DRAFT 2026-12-11, written by Claude Code while Asmit was offline. Asmit reviews and finalises before any
labelling (DATA.md §5). Rulings match the T2 truth taxonomy (DATA.md §3.2, ADR-013, ADR-019) so T1 and T2 can be
scored by the same code.

## 1. Unit
One column-level lineage edge `source_table.source_col -> target_table.target_col` with exactly one type, or one
indirect edge `source_table.source_col -> target_table` (whole table) with an indirect type.
Write one JSON object per line in `docs/annotation/labels/<pass>.jsonl`:
`{"item": "<file>#<statement>", "src": "...", "dst": "...", "type": "...", "uncertain": false, "note": "", "origin": "human-only"}`
`origin` is `human-only` or `model-prelabelled` (a model suggested it and a human verified it; DATA.md §5).

## 2. Types
Direct (the value flows):
| type | definition | example 1 | example 2 |
|---|---|---|---|
| identity | value copied unchanged, rename allowed | `product_category_name as category_name` | `select order_id` |
| transformation | value changed row by row | `cast(price as numeric(12,2))` | `cast(a as date) - cast(b as date)` |
| aggregation | many rows to one value | `sum(price)` | `count(order_item_id)` |
| window | value from other rows of a partition | `first_value(email) over (...)` (also the order-by columns) | `rank() over (... order by gmv)` (gmv is an input) |
| conditional | value chosen by a condition | `case when status in (...) then 0 else 1 end` | `coalesce(english, raw, 'unknown')` (every branch input) |

Indirect (decides which rows exist or are combined, not the value), target = the whole table:
| type | definition | example |
|---|---|---|
| filter | WHERE / HAVING / FILTER columns | `where counts_for_gmv = 1` |
| join | join keys (both sides) | `on p.customer_id = c.customer_id` |
| group_by | GROUP BY and PARTITION BY keys that are not already value inputs | `group by customer_unique_id` |

## 3. Edge cases (rulings)
- **SELECT \***: one identity edge per column the star expands to at the time of the run; name the columns.
- **CTE shadowing**: resolve names to the CTE, not to a table of the same name (`with fct_orders as (...)`).
  Edges go from the CTE's own sources, through it, to the target; the CTE itself is not a dataset.
- **Self-joins**: label each alias separately but edges point at the one physical table.
- **CASE / COALESCE**: every column in any branch or condition is a `conditional` input.
- **Window functions**: the windowed column and the ORDER BY columns are `window` inputs; PARTITION BY keys are
  `group_by` indirect edges unless already a value input.
- **count(\*)**: reads no column; no direct edge. Row existence comes from filter/join/group_by edges.
- **MERGE / UPDATE**: the target columns written get edges from the source expressions; the ON keys are `join`;
  rows deleted by a separate statement are `filter` on the deleting condition's columns.
- **Set operations (UNION etc.)**: each branch's column feeds the output column, same type as within the branch.
- **Literals and functions of no column** (`now()`, `'mart.monthly_kpis'`): no edge.
- **Multi-statement tasks**: label each statement; a table dropped and recreated is the same dataset.

## 4. Out of scope
Dynamic SQL built at run time, stored procedures, Python dataframe code. Note them as `uncertain` with reason
`out-of-scope` if they appear inside an item.

## 5. Uncertainty
Mark `uncertain: true` with a note. Uncertain edges are excluded from F1 and kappa and counted separately.

## 6. Agreement (DQ12)
At least 20% of items double-annotated: a second person if possible, else a blind re-annotation by the same
person after at least 14 days, reported as intra-rater. Pass files: `labels/pass1.jsonl` and `labels/pass2.jsonl`
(pass2 holds only the double-annotated items). Thresholds: edge-set F1 >= 0.90; Cohen's kappa >= 0.80 on types of
edges both passes found. Disagreements and their adjudication go to `ADJUDICATION.md`.
