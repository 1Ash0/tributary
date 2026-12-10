# Data card: datahub-sql-goldens
Status: RETRIEVED and inspected (M0). Unaudited; the same tier caveat as sqllineage applies in part (see below).

- Source URL: https://github.com/datahub-project/datahub (directory `metadata-ingestion/tests/unit/sql_parsing/`, with `goldens/` and `aggregator_goldens/`)
- License / terms (quote the clause that permits this use): **Apache-2.0**, LICENSE file read 2026-11-30 ("Apache License Version 2.0, January 2004"; sha256 prefix 37935589a517ee8f). Apache-2.0 permits use, reproduction and distribution with the license and notices kept and changes stated.
- Retrieved on: 2026-11-30, sparse blobless shallow clone into `raw/corpus/datahub-sql-parsing/` (only the two golden directories and `LICENSE`; about 6 MB; gitignored).
- Version / commit: `64a61c134372c743d56166acad449ab3bf20fe09` (committed 2026-11-29), branch `master`. The directory changes daily, so only this commit is the corpus.
- Identity (git tree hashes at that commit): `goldens/` = `f333adec73b9cf271fba3bc41fe08e0a95d5ed04`, `aggregator_goldens/` = `0d7e7bdb0c642892cbc7cfe29598361769828a04`.
- Tier: unaudited until DATA.md §5 annotation and agreement pass; then T1
- Structure: test modules such as `test_sqlglot_lineage.py` and golden JSON expected outputs. DataHub's parser is built on sqlglot, so the goldens describe what sqlglot-based lineage produced and a human accepted.
- Format (inspected 2026-11-30): `goldens/` has 167 JSON files, each an expected parse result with keys `query_type`, `query_type_props`, `query_fingerprint`, `in_tables`, `out_tables`, `column_lineage`, `joins`, `debug_info`. A column-lineage entry has `downstream` (table URN, column, type), `upstreams` (table URN, column) and `logic` (`is_direct_copy` and the column expression). So it records only a direct-copy flag, not our seven transformation types. **The input SQL is not in the JSON**; it lives in the Python test modules, so each golden must be paired with its SQL by test name. `aggregator_goldens/` has 26 entries.
- Counts (2026-11-30): 167 goldens in `goldens/`; 132 of them contain column lineage, with 304 upstream column references in total. Name prefixes suggest dialects: snowflake 42, clickhouse 15, bigquery 14, postgres 12, databricks 7, redshift 6, plus generic `insert`, `select`, `star`, `create` cases. Only about 12 are Postgres.
- Null-rate bounds: not applicable
- Known biases and gaps:
  - Goldens are the tool's own accepted output, not independent truth. Scoring a sqlglot-based engine on them is circular unless labels are re-annotated by hand.
  - Several recent commits touching this area credit AI coding tools as co-authors (visible in the directory's commit list, 2026-11-25), so some expected values may not be human-derived. Record commit provenance per file before use.
  - Many dialects; includes stored-procedure and MSSQL cases outside Tributary's Postgres focus.
- Allowed uses: Apache-2.0 allows copying with notices; still prefer pointer + our own annotation labels. SQL cases may seed the annotation pool.
- Forbidden uses: using the goldens as ground truth without re-annotation; benchmarking sqlglot-derived engines on them without stating the circularity.
