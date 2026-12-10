# 2026-12-11 — first full Airflow run of the Estate (M1 slice 5)

**Status: smoke observation, not a result.** No experiment has run: E1 is not preregistered (rule 8), and
nothing here may be quoted as a finding (rule 3). It records what the capture pipeline produced, so slice 5
can be checked and so E1's preregistration knows what the raw events look like.

Run record: `results/runs/20261210T215519_487569a.json` (all 7 Dags success; 116 OpenLineage events in
`datasets/events/openlineage.jsonl`, file transport, stored unchanged).

## What the run proved
- The asset chain works: ingest (manual trigger) -> PII (both assets) -> dbt -> four mart consumers.
- Airflow-written PII equals `make estate` PII: content hashes `9620a784ca80…` and `3f89608046dc…` match.
- The approval task timed out to its safe default, Reject, with `responded_by` empty (no fake approval).

## Raw capture, per task (COMPLETE events only; inputs/outputs counted by dataset name)
| task | coverage hypothesis | inputs | outputs | column lineage facet |
|---|---|---|---|---|
| estate_ingest.create_raw_tables | sql-operator-supported | 0 | 10 | no |
| estate_ingest.copy_raw | sql-operator-supported | 0 | 1 | no |
| estate_category_merge.merge_category_daily | sql-operator-supported | 2 | 1 | yes |
| estate_category_merge.snapshot_kpis | multi-statement-sql | 1 | 1 | yes |
| estate_category_merge.log_row_counts | parameterized-insert | 0 | 0 | no |
| estate_dbt_build.* (Bash) | dbt | 0 | 0 | no |
| every Python, mapped, custom, LLM and approval task | various | 0 | 0 | no |

Leads for E1, not conclusions: copy_raw runs 9 COPY statements but reports one output; the hook-based PII
task logged "3 SQL hook lineage extras" yet its COMPLETE event lists no datasets (check START/RUNNING events
and the facet layout before saying anything). Scoring belongs to `make score` and the preregistered E1.

## Later the same day: what OpenLineage actually declared (observation, not a result)
Loading all 246 captured events into the lakehouse (`python -m lakehouse.load_ol`) gives only 14 `extracted-ol`
edges: 3 table edges and 11 column edges, all from the two SQL tasks of `estate_category_merge`. dbt runs inside
a Bash task and emits nothing; the PII injectors and COPY emit SQL-hook events without usable lineage. C3 parses
121 column edges and 46 indirect edges from the same SQL. This is the coverage gap E1/E2 are designed to
measure; no accuracy is claimed here (E1 not registered).
