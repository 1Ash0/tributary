# Data card: cal-itp-data-infra
Status: CLONED and MINED for operator counts (M0). Pointer-only: ADR-008 accepted 2026-11-29. The clone lives in `raw/corpus/cal-itp-data-infra/` (gitignored); nothing from it is copied into tracked files.

- Source URL: https://github.com/cal-itp/data-infra
- License / terms (quote the clause that permits this use): **AGPL-3.0**, LICENSE file read 2026-11-29. Relevant text, §2: "You may make, run and propagate covered works that you do not convey, without conditions so long as your license otherwise remains in force." §0 defines "convey" as propagation "that enables other parties to make or receive copies". So: study the code privately and publish only our own labels (commit hash, file path, line range, our annotation); never copy its code, SQL or Dags into this repo, the site or the report. Quoting source in a post would be conveying; do not. Not legal advice; Asmit delegated the decision and ADR-008 accepted this reading on 2026-11-29.
- Retrieved on: 2026-11-29, shallow clone (`--depth 1`, working tree about 523 MB). Git history is NOT present, so T3 fault mining from history still needs a deeper fetch.
- Version / commit: **987ba6e7aeef92f72c9361e908b0e0b7c85ea391** (committed 2026-11-25), branch `main`.
- sha256 of raw files: PENDING (commit hash is the identity; record a tarball hash too)
- Tier: T1 (annotated SQL subset), T3 (schema-change history), operator-mix source
- Structure (from the repo README): `airflow/` Dags (ETL, Apache Airflow); `warehouse/` dbt project that builds and tests BigQuery models. Python 3 codebase; mypy run on Dags.
- Schema (table, column, type, key, nullable): not applicable (code corpus). Planned extracts: `data/corpus/operator_mix.json` (counts only), annotation sample list (paths and line ranges), fault recipes by commit hash.
- Counts (from `data/corpus/operator_mix_calitp.json`, AST of `airflow/`): 132 Python files, 42 files defining Dags, 52 `DAG(...)` calls plus 4 `@dag` decorators, 38 distinct operator names instantiated of which almost all are custom (41 subclasses of BaseOperator); only `BashOperator` (1), `DummyOperator` (1) and `LatestOnlyOperator` (10) are stock; 5 `@task` and 1 `@task.branch`; 36 `expand`/`partial` calls; no `SQLExecuteQueryOperator`. dbt models and usable commits not counted yet.
- Null-rate bounds: not applicable
- Known biases and gaps:
  - BigQuery dialect plus Jinja; Tributary is Postgres-first, so this is T1-only and the dialect must be stated in results.
  - dbt models may not compile offline (needs BigQuery connection and macros). Compile feasibility is an open test; if it fails, annotate Jinja-free models only and record the selection bias.
  - One public-sector transit agency's pipelines (GTFS data); not representative of e-commerce.
  - The repo may contain real names or emails in comments or configs. Never copy any into this project.
- Allowed uses (pointer-only): mine operator counts, choose and label a stratified sample by reference, mine git history for fault recipes that point to commits.
- Forbidden uses: copying any file or snippet into this repo, the playground or posts; redistributing a clone; running its pipelines against real systems; using credentials.
