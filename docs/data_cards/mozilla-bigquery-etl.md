# Data card: mozilla-bigquery-etl
Status: RETRIEVED in part (M0): `dags.yaml` and `LICENSE` only; query files are counted from the git tree, not downloaded. Pointer-only.

- Source URL: https://github.com/mozilla/bigquery-etl
- License / terms (quote the clause that permits this use): **MPL-2.0**, LICENSE file read 2026-11-29. §2.1 grants the right to "use, reproduce, make available, modify, display, perform, distribute, and otherwise exploit" contributions. §3.1: distribution of Covered Software in Source Code Form must be under MPL, with notice of how to obtain the license. §3.3: a Larger Work may be distributed under other terms if the MPL files themselves stay MPL. §3.4: license notices must not be removed. So copying whole files is allowed when they keep their notices and stay MPL; pointer-only is simpler and is the default. Not legal advice.
- Retrieved on: 2026-11-30, sparse blobless shallow clone into `raw/corpus/mozilla-bigquery-etl/` with only `dags.yaml` and `LICENSE` checked out (gitignored). The full repo (about 160 MB) was not fetched.
- Version / commit: `78fd7f77d1ed6c46847f9031e87ad7166fcccbbb` (committed 2026-11-26), branch `main`.
- sha256 of `dags.yaml`: `a121d2437cef01f8d4d4e3300f54059cb3542dd1557caf16408b4f181283945e`. SQL files not downloaded, so no per-file hashes yet.
- Tier: T1 (annotated SQL subset)
- Structure (from the repo's AGENTS.md, read 2026-11-29): `sql/<project>/<dataset>/<table_v1>/` with `query.sql` (Jinja2 template), `metadata.yaml` (owners, description), `schema.yaml` (output schema), optional `checks.sql`; `dags.yaml` defines Airflow DAGs; `sql_generators/` produce SQL; `tests/sql/` mirrors `sql/`.
- Why it helps: each query has a declared output schema (`schema.yaml`) next to its SQL, and queries are assigned to Airflow DAGs, so SQL, output columns and scheduling are all in one public repo.
- Schema (table, column, type, key, nullable): not applicable (code corpus).
- Counts (2026-11-30): `dags.yaml` defines **159 DAGs**, each with `schedule_interval`, `default_args`, `description`, `tags`, `catchup`, `max_active_runs`, `repo`; the most common schedules are daily cron at 04:00 (20 DAGs), 02:00 (18) and 03:00 (18). From the git tree at that commit: 978 `query.sql`, 1,216 `schema.yaml`, 2,353 `metadata.yaml` files, 501 files under `sql_generators/`. The generators mean many queries are templated, so counts overstate independent samples.
- Null-rate bounds: not applicable
- Known biases and gaps: BigQuery SQL with Jinja2 templates, so compile/render feasibility must be tested; many generated queries (`sql_generators`) may be near-duplicates, which would inflate counts and must be de-duplicated before sampling; Mozilla product telemetry domain.
- Allowed uses (pointer-only): sample SQL by reference for T1 annotation; count templates and DAG definitions.
- Forbidden uses: copying queries into this repo or posts unless whole files keep their MPL notices and stay MPL (license read; pointer-only is the default); treating generated near-duplicates as independent samples.
