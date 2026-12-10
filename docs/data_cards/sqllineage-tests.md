# Data card: sqllineage-tests
Status: RETRIEVED and inspected (M0). Not audited, so not T1 yet. See the tier problem below.

- Source URL: https://github.com/reata/sqllineage (test suite under `tests/`)
- License / terms (quote the clause that permits this use): **MIT**, LICENSE file read 2026-11-30 (starts "MIT License  Copyright (c) 2019"; sha256 prefix 1562a639d7aeab4f). MIT permits use, copying, modification and distribution provided the copyright and permission notice are kept with copies.
- Retrieved on: 2026-11-30, sparse blobless clone of tag v1.5.9 into `raw/corpus/sqllineage/` (only `tests/` and `LICENSE`; gitignored).
- Version / commit: pin the **v1.5.9** tag (released 2026-09-05; also the PyPI version in `docs/pins/core-env.txt`). Commit hash of the tag recorded at retrieval. The default branch `master` is still active (2026-11-28), so do not track it.
- Hash / identity: commit `e9804b406285695f8ca3d5ea29ae4e7d5799ada2` (2026-09-05); git tree hash of `tests/` = `5e95f893800eca68da8d8123e7edbf07e01cacbb`.
- Tier: T1 **after audit**. Until then, "unaudited".
- Format (inspected 2026-11-30): expected lineage is written as **Python test code**, not data files. Each test holds a SQL string and a call to `assert_column_lineage_equal(sql, [(ColumnQualifierTuple(col, table), ColumnQualifierTuple(col, table)), ...])` or `assert_table_lineage_equal(...)`. Edges are source-to-target column pairs; **no transformation type is recorded**, so the `transformation type` half of DATA.md section 5 labels must be added by human annotation. Layout: `tests/sql/column/` (about 20 files by construct: case_when, cast, cte, join, merge, update, union, lateral alias, wildcard, metadata) and `tests/sql/table/`. Extraction needs a small Python AST reader, not a data parser.
- Counts (grep of call sites, 2026-11-30): 160 `assert_column_lineage_equal(` calls in `tests/sql/column/` and 187 `assert_table_lineage_equal(` calls in `tests/sql/table/`; 61 Python test files overall. Edges per call vary, so edge counts are not known yet.
- Null-rate bounds: not applicable
- **Tier problem found 2026-11-30:** DATA.md defines T1 as "real code or SQL from real projects". These tests are short human-written snippets with placeholder names (`tab1`, `col1`), not SQL from real projects. They are human-labelled, but not real-project SQL. Proposal: use them as a *minimal-construct* set labelled `T1-minimal` (never mixed into T1 numbers) or annotate them as a separate stratum; Asmit decides. Real-project T1 SQL has to come from Cal-ITP and Mozilla.
- Known biases and gaps:
  - Tests were written by the tool's developers to exercise the tool; they skew toward constructs the tool handles or has had bugs with, not toward what real pipelines contain.
  - sqllineage's test expectations are the tool's own notion of lineage; they may encode its limits (e.g. unexpanded `*`). They need human audit under DATA.md §5 before counting as truth. The README itself shows `*` left unexpanded and ambiguous columns left unassigned without metadata.
  - Dialect mix is wide; Tributary is Postgres-first (PROJECT.md non-goals).
- Allowed uses: T1 corpus for lineage-engine scoring (after audit); worked examples for annotation guidelines.
- Forbidden uses: scoring sqllineage against its own tests as if independent; publishing results without the audit labels.
