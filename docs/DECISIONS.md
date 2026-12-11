# DECISIONS.md — ADRs (append-only)

Template:
```
## ADR-NNN: title
Date:
Status: proposed | accepted | superseded by ADR-xxx
Context:
Decision:
Alternatives considered:
Consequences:
```

## ADR-001: Zero-cost, local-first
Status: accepted. No paid APIs or hosting. Local models only. Public demo is a static replay.

## ADR-002: Pin versions
Date: 2026-11-29
Status: accepted 2026-11-29 (Asmit delegated the call). dbt and core verified natively, Airflow verified in Docker; the M1 `make setup` is still the end-to-end proof
Context: STACK.md requires exact pins. Versions below come from PyPI, Airflow's published constraints file and Docker Hub on 2026-11-29. Each Python environment was resolved with `uv pip compile` (a dry run). **Nothing has been installed or run yet.** The full resolved lists are in `docs/pins/`.
Decision:

**Machine facts that drive the choices** (read 2026-11-29): Windows 11, Python 3.13.5, uv 0.11.3, Docker 29.5.2, git 2.49.0. 8 cores / 12 threads (i5-12450H), 15.7 GB RAM (about 1 GB was free when measured, so close other apps before heavy runs), Intel integrated graphics only, no NVIDIA GPU, 174 GB free on E:. Ollama is not installed. Consequence: local models run on CPU only; keep them to about 4B parameters.

**Three Python environments, not one.** A joint resolve of Airflow 3.4.0 and dbt-core failed (Airflow's constraints conflict with dbt-core's dependencies), so they must be separate. All on Python 3.13.

| Environment | Pins (exact) | File |
|---|---|---|
| `airflow` | apache-airflow 3.4.0 with Airflow's `constraints-3.4.0/constraints-3.13.txt`; apache-airflow-providers-openlineage **2.21.0** (the version in those constraints; PyPI latest is 2.21.1, not used); openlineage-python 1.55.0; openlineage-sql 1.55.0; providers postgres 7.1.1, standard 1.21.0, common-sql 2.4.0, common-compat 1.23.0; SQLAlchemy 2.0.55 | `docs/pins/airflow-env.txt` |
| `dbt` | dbt-core **1.11.17**; dbt-postgres 1.11.0; dbt-adapters 1.24.6; psycopg2-binary 2.9.13. Changed from the first pass (1.12.7): dbt-core 1.12 pulls `dbt-core-experimental-parser`, a package whose installer downloads a 64 MB Rust binary from GitHub releases (checked against a sha256 in the sdist; I read its build script and did not run it by hand). On this network GitHub downloads ran at about 40 KB/s, and 1.11 matches the 1.11.0 Postgres adapter series anyway. dbt-core 1.11.0 and 1.11.1 are yanked on PyPI; do not pin them. **Installed and verified** (see smoke results) | `docs/pins/dbt-env.txt` |
| `core` (capture, lineage, lakehouse, agents, harness) | sqlglot 30.35.0; pyiceberg 0.12.0 (with sql-sqlite, pyarrow, duckdb extras); duckdb 2.0.1; pyarrow 26.0.1; Faker 40.63.0; pandera 0.36.0; sqllineage 1.5.9; openlineage-python 1.55.0; ollama (Python client) 0.6.3; mcp 2.3.0; temporalio 1.37.0; opentelemetry-sdk 1.45.2; numpy 2.5.5; scipy 1.18.1; statsmodels 0.15.0; psycopg 3.3.9; pydantic 2.14.4 | `docs/pins/core-env.txt` |

**Services (Docker image tags)**
- Postgres: `postgres:16.16` (latest 16.x on Docker Hub, 2026-11-26). Digest to be recorded at first pull.
- Recorded 2026-12-11 by the first full `make setup` (`docs/pins/images.txt`): `postgres:16.16` sha256:ce81150802644ddfac1db4da9e63be6f2a3818aa6ee98a7a28838aeea65dc37a; `apache/airflow:3.4.0-python3.13` sha256:a8d9d19c563c768b2bc605ef26440f28a9164ea886064e99c599b057432ff572. All 144 packages in `docs/pins/airflow-env.txt` matched the image exactly (9 key packages checked as hard failures, the rest as reported differences: none). This is the end-to-end proof for the pins except the Estate smoke Dag, which needs the generator (M1 slice 2).
- Marquez (optional comparison backend only): release 0.50.0 (published 2024-10-24). The latest release found; the repository itself is still active (last push 2026-11-23). Image tag and digest recorded at first pull.
- Jaeger, Temporal dev server: pin at the start of M3/M4 (when built, per ROADMAP); not needed earlier. Recorded here as intentionally deferred, not forgotten.

**Local models (Ollama, CPU only).** Ollama itself is not installed; install it before M3. Candidates by size, from the Ollama library page: `qwen3:4b` (about 2.5 GB), `gemma3:4b` (about 2.5 GB plus 0.85 GB vision projector, which we do not need), larger `qwen3:8b` only if RAM allows. Not pinned yet: the exact digest can only be read after `ollama pull`. Rule: each experiment records model name, quantization and `ollama show` digest. Final choice belongs in M3 (gate G20).

**Smoke-install results (2026-11-29, this machine).**
- `dbt` env: **installed and working** (native Windows, Python 3.13). dbt-core 1.11.17 with the Postgres adapter 1.11.0. An offline `dbt parse` of a two-model test project produced a manifest in which model `b` depends on model `a`. No database connection was tested from this environment.
- `airflow` env: **verified in Docker, not natively.** Airflow's own Quick Start lists WSL as a Windows prerequisite, so the runtime lives in Docker. The official image `apache/airflow:3.4.0-python3.13` (3.21 GB, Python 3.13.18) already contains exactly the pinned versions: apache-airflow-providers-openlineage 2.21.0, postgres 7.1.1, standard 1.21.0, openlineage-python 1.55.0, task-sdk 1.4.0, SQLAlchemy 2.0.55 (it also ships pandas 3.1.0). I ran Airflow `standalone` against `postgres:16.16` (both pulled and running; Postgres reported 16.16), executed a 4-task Dag that wrote tables in Postgres, and captured 20 OpenLineage events with the file transport. Run result: success; all three output tables had 2 rows. Events and Dag are in `docs/notebook/evidence/`. The containers were removed afterwards; the images remain. Containers used a 2.5 GB memory cap and about 1.3 GB at idle, which fits on this machine only with other apps closed (about 0.9 GB of host RAM was free).
- `core` env: **installed and verified** in `.venvs/core-b` (Python 3.13.5, native Windows) with a separate uv cache. All 96 pinned packages match `docs/pins/core-env.txt`; the main libraries import; Faker output for a fixed seed repeated within a run (cross-process repeat not tested); sqlglot column lineage on a CTE that shadows a table name resolved `orders_count` to `fct_orders.order_id`; two appends to an Iceberg table in a SQLite catalog gave 2 snapshots, and reading the first snapshot returned 1 row (time travel works); DuckDB 2.0.1 read `raw/olist` orders and counted 99,441 rows, matching the card; pandera validated the orders table (unique order_id, allowed statuses); an OpenLineage client event built; sqllineage parsed a simple insert. Check script: `docs/notebook/evidence/core_env_smoke_checks.py`. One finding: DuckDB 2.0 removed `fetchone()` on relations (use `fetchall()`), so DuckDB 1.x code examples can fail. The first attempt (`.venvs/core`) is an empty leftover and can be deleted.
- What went wrong on the way (so it is not repeated): (1) GitHub release downloads crawled at about 40 KB/s, which is why dbt-core stays at 1.11; (2) the first `core` install stalled after the machine slept and kept a uv cache lock on the numpy wheel, which blocked a second install for 300 s; the fix was a separate cache directory (`.venvs/.uvcache`, gitignored). I could not stop the stalled process (the environment denied that action), so it may still be running; ending it is harmless. (3) The install script I wrote also queued a native Airflow install; that is not wanted and may be running, same remark.
**Acceptance means** "these pins resolve and the key pieces ran", not "the whole stack works". The remaining proof is the M1 `make setup`, which must build all environments from `docs/pins/` and run the Estate's smoke Dag with captured events. If that fails, supersede this ADR.

Alternatives considered:
- Provider 2.21.1 (newer) instead of 2.21.0 (in Airflow's constraints). Rejected: constraints are the tested set; revisit if a needed fix is only in 2.21.1.
- One environment for everything. Rejected: it does not resolve (Airflow vs dbt).
- DuckDB 1.x. Rejected: Airflow's constraints already use 2.0.0 and the core env resolves 2.0.1; staying on 2.x avoids a TPC-DS generator change mid-project (v4 generator arrives with DuckDB 2.0).
Consequences: Airflow-side code may use DuckDB 2.0.0 (constraint) while the scoring env uses 2.0.1; treat DuckDB files as readable by both, and never share one live DuckDB database file between envs. Pins change only via a new ADR.

## ADR-003: Real data first, tiered truth
Status: accepted. Core company on a real public dataset; truth by construction verified by perturbation testing; real-code corpus annotated under protocol; synthetic data never in headline results.

## ADR-004: Iceberg as metadata store, append-only facts with provenance
Status: accepted. Time travel via snapshots and recorded_at; validity via valid_from/valid_to.

## ADR-005: Learning gates outside the coding session
Status: accepted; blocking part superseded by ADR-011 (2026-12-11). Concepts in PRIMER.md; Claude Code tracks gates and does not teach.

## ADR-006: Estate spec format and scope
Date: 2026-11-29
Status: accepted 2026-12-11 (Asmit: "Accept both", after the spec review and decisions D1 to D8). Covers the format, the metric definitions, the realism of `models.yaml` and the PII plan (pt_BR, seed 20260101). Spec changes from here on need a new ADR or a dated decision note in the spec.
Context: DATA.md §3.1 and ARCHITECTURE.md C1 say the Estate is generated from `estate/spec/`, which is the single source of truth; the truth manifest is generated from it, never hand-edited. Facts from M0 research that shape the spec:
- The Airflow OpenLineage provider extracts lineage in this order: custom extractor, then operator OpenLineage methods, then hook-level lineage, then inlets/outlets, else nothing. `PythonOperator` is documented as a "black box" whose inputs and outputs usually cannot be extracted, except through hook-level lineage. SQL operators are supported only when their hook is supported.
- So the Estate must contain tasks in each coverage class, because that is where captured metadata and truth diverge.
Decision (proposed): YAML spec with these top-level files under `estate/spec/`:
1. `sources.yaml`: raw Olist files (file name, expected sha256, declared keys, foreign keys, null-rate bounds). Filled from the downloaded data, never from documentation pages.
2. `tables.yaml`: every table and column in raw, staging and mart layers, type, key flags, `pii: true|false`, and `origin: real|synthetic` for PII columns.
3. `pii.yaml`: Faker injection plan (target columns, locale, seed). Locale and seed are spec values, not code defaults.
4. `glossary.yaml` and `metrics.yaml`: terms and their column links; metrics as SQL (GMV, AOV, late delivery rate, repeat purchase rate, review score).
5. `pipelines.yaml`: Dags, tasks, operator class, declared inputs/outputs, schedule/trigger. Each task carries a `ol_coverage` tag from this set: `sql-operator-supported`, `sql-operator-unsupported`, `python-black-box`, `python-with-hook-lineage`, `bash`, `dbt`, `dynamic-mapped`, `asset-triggered`, `human-approval`, `llm-task`. A coverage tag is a hypothesis about the provider, checked by running it, not a truth label.
6. `mix.yaml`: target operator mix, with its source stated (Airflow example Dags and, if ADR-008 allows, mined real Dags).
Required pipeline content (from ARCHITECTURE C1): SQL operators, dbt, PythonOperator/`@task` with pandas, Bash, dynamic task mapping, Asset-triggered Dags, one human-approval step, one LLM task using a local model.
Alternatives considered: (a) Python-defined spec (rejected: harder to review and diff); (b) deriving truth by parsing the generated Dags (rejected: circular, truth must come from the spec and be checked by perturbation per DQ8).
Consequences: any spec change regenerates Dags, dbt models and the manifest. Next step: write the YAML files once Olist is downloaded; then DQ7 review. Not started: the YAML itself.
Status of the YAML (2026-11-29): `estate/spec/` now holds `sources.yaml`, `pii.yaml`, `models.yaml` (16 models, 106 columns, each with inputs and a transformation type), `metrics.yaml` (5 metrics and 8 glossary terms), `pipelines.yaml` (7 Dags, 15 tasks, 3 assets) and `mix.yaml`. A reference check I ran (a scripted DQ7 subset: every input column exists, no dangling glossary, metric or pipeline references, model order respects dependencies) passed. **Not done**: the generator, the DQ8 perturbation test, and a mined operator mix (`mix.yaml` is a placeholder). Several metric definitions are choices the data forced (documented in `metrics.yaml` under `decision`) and need Asmit's review.
Evidence for the coverage hypotheses (Docker smoke run, n=1, exploratory; see PRIOR_ART.md and `docs/notebook/evidence/`): the raw-psycopg2 Python task reported no inputs or outputs; the PostgresHook Python task produced per-query child events with reads and DDL outputs but no output for parameterized INSERTs; a multi-statement SQL task attached a column-lineage facet for a nonexistent column to a second output; transformation types came back empty. So the `python-black-box`, `python-with-hook-lineage` and `sql-operator-supported` tags are reasonable starting hypotheses, and the spec should add a `multi-statement-sql` task and a parameterized-insert case.
Real-corpus evidence for the mix (2026-11-29): the one mined corpus (Cal-ITP `airflow/`, commit 987ba6e, AST static counts) is dominated by custom operator classes (41 BaseOperator subclasses), with 1 BashOperator, 5 `@task`, 36 dynamic-mapping calls, and no stock SQL operator. One organisation only; it is not a prior for the Estate, but it motivated a `custom-operator` task in `pipelines.yaml`. `mix.yaml` still has no final weights.
Second corpus (2026-11-30): Airflow 3.4.0 examples and provider system tests (761 files, 513 Dag files, 2,877 operator call sites over 1,024 names): about 48% cloud-provider operators, BashOperator 174, SQLExecuteQueryOperator 64, PythonOperator 59, `@task` 526, dynamic mapping 33, Asset/Dataset 72, `HITLOperator` 4 and `ApprovalOperator` 2 (import path `airflow.providers.standard.operators.hitl`), and no LLM or agent operators. It disagrees sharply with Cal-ITP, so `mix.yaml` records both and states that the Estate's mix is a design choice covering each task class; results are to be reported per class, not weighted to an imagined real proportion.
Common AI Provider: operators `LLMOperator` and `AgentOperator` have no OpenLineage code at repo HEAD (checked 2026-11-29), so the `llm-task` tag is expected to produce no dataset lineage.
Review 2026-12-11 (`docs/notebook/2026-12-11-spec-review.md`): three defects fixed (asset race, window tiebreak, wrong grain) and decisions D1 to D8 applied on Asmit's "Yes, all recommended". Now 18 models, 117 columns, 16 tasks; the saved reference check passes. Accepted the same day (see Status).

## ADR-007: Olist license handling (CC BY-NC-SA 4.0)
Date: 2026-11-29
Status: accepted 2026-11-29 (Asmit delegated the call: "whatever you think is necessary"; it only restricts what we publish, so it is cheap to reverse)
Context: The Kaggle page lists CC BY-NC-SA 4.0 for Olist. The legal code was read on 2026-11-29 (https://creativecommons.org/licenses/by-nc-sa/4.0/legalcode.en). Relevant terms:
- §2(a)(1): the licensor grants the right to "reproduce and Share the Licensed Material, in whole or in part, for NonCommercial purposes only" and to "produce, reproduce, and Share Adapted Material for NonCommercial purposes only".
- §1: NonCommercial means "not primarily intended for or directed towards commercial advantage or monetary compensation".
- §3(b) ShareAlike applies "if You Share Adapted Material You produce": the Adapter's License must be CC BY-NC-SA 4.0 or later, or a compatible license, and may add no further restrictions.
- §3(a): attribution, indicate modifications, and link the license when Sharing.
- Private use without Sharing is not restricted by these conditions. The Estate (Olist plus synthetic PII) is Adapted Material.
This is a reading of the license text, not legal advice.
Decision (proposed): (1) Do not commit or host the raw CSVs or generated Estate data in the public repo or the site. Ship a download-and-verify script plus sha256 hashes. (2) If Estate data is ever shared, share it under CC BY-NC-SA 4.0 with attribution to Olist and a note that it was modified (synthetic PII injected). (3) Keep the project non-commercial; no paid tier or sponsorship tied to the dataset. (4) Before M6, review exactly what the playground replays contain.
Alternatives considered: (a) share the Estate publicly under CC BY-NC-SA 4.0 now (allowed, but adds obligations; defer); (b) switch the core company to another dataset (large rework; not needed because non-commercial research fits the license).
Consequences: users download Olist from Kaggle themselves (login). Asmit performs the download. `make estate` needs a documented local path. Results in the report that quote Olist-derived rows are limited to what attribution plus ShareAlike allows.

## ADR-008: Real-code corpus after the GitLab source became unavailable
Date: 2026-11-29
Status: accepted 2026-11-29 for the pointer-only use of cal-itp/data-infra (AGPL-3.0) and mozilla/bigquery-etl (MPL-2.0). Asmit delegated the call ("whatever you think is necessary"); I chose pointer-only because AGPL §2 places no conditions on running or studying code without conveying it, so nothing is copied into this repo, the site or posts. Reversible: if this reading is later doubted, drop Cal-ITP and fall back to the sqllineage and DataHub corpora. Cloning (about 300 MB and 160 MB) still needs a separate go-ahead.
Context: DATA.md's primary T1/T3 source, `gitlab.com/gitlab-data/analytics`, is unavailable (sign-in wall logged out; 404 logged in; confirmed by Asmit on 2026-11-29). Candidates were vetted from GitHub metadata and license files (details and the per-candidate table in `data_cards/gitlab-analytics.md`; per-source cards listed below). Findings:
- **cal-itp/data-infra**: AGPL-3.0; `airflow/` Dags and `warehouse/` dbt project (BigQuery); active (pushed 2026-11-25). LICENSE read. AGPL §2 says you may "make, run and propagate covered works that you do not convey, without conditions"; "convey" means making copies available to others. So reading and analysing it privately, and publishing only our own labels that point to commit/file/line (no copied code), does not convey the work. Not legal advice.
- **mozilla/bigquery-etl**: MPL-2.0; `sql/<project>/<dataset>/<table>/query.sql` (Jinja2), `schema.yaml`, `metadata.yaml`, and `dags.yaml` defining Airflow DAGs; active. **LICENSE read 2026-11-29**: §2.1 grants the right to "use, reproduce, make available, modify, display, perform, distribute"; §3.1 requires that distribution of Covered Software in Source Code Form stays under MPL with notice of how to get the license; §3.3 allows a Larger Work under other terms if the MPL files stay MPL; §3.4 forbids removing license notices. So copying whole files is allowed if they keep their notices and stay MPL; pointer-only is still simpler and is what we do first. BigQuery SQL.
- **datahub-project/datahub**: Apache-2.0; SQL-parsing golden files under `metadata-ingestion/tests/unit/sql_parsing/goldens` and `aggregator_goldens`. Goldens are expected outputs produced by DataHub's own parser, so they are not independent truth; they need audit (DATA.md §5). Several recent commits to this area are credited as co-authored by AI tools, so label provenance must be checked.
- **reata/sqllineage tests**: MIT; same audit caveat.
- **duneanalytics/spellbook**: Business Source License 1.1 (LICENSE read). The additional use grant forbids use "for a Data or Analytics Platform"; non-production use is allowed; it converts to GPL in March 2027. Rejected: a public playground and benchmark sits too close to that restriction.
- Rejected: gonzaloremi/olist (no license, no dbt/Airflow), dagster-io/dagster-open-platform (no license, Dagster), Levers-Labs/SOMA-B2B-SaaS (no license), dbt-labs/jaffle-shop (no license; the archived jaffle-shop-classic is Apache-2.0 but a toy), mattermost data warehouse (not found under that name).
- Secondary: davidgasquez/filecoin-data-portal (MIT, active, dbt, small) and cagov/data-infrastructure (MIT, small, mostly infrastructure). Neither checked for Airflow Dags.
Decision (proposed):
1. Real Dags and dbt for operator mix and T3 faults: **cal-itp/data-infra, pointer-only** (pinned commit hash; record file paths and line ranges; copy nothing into the repo). Needs Asmit's explicit yes because of AGPL.
2. SQL for annotation (T1): draw from **mozilla/bigquery-etl** (also pointer-only until its license text is read) plus Cal-ITP dbt models, with the BigQuery dialect noted in the card. This fits DATA.md's rule that non-Postgres dialects are parsed only for T1. If dbt/Jinja models cannot be compiled offline, annotate Jinja-free models only and record the bias.
3. T1 expected-lineage corpora needing audit: sqllineage tests and DataHub goldens.
4. Operator mix baseline: Airflow example Dags (Apache-2.0), always labelled as demo-like.
Alternatives considered: use authenticated access to GitLab (rejected, ADR-001/DATA.md public-data rule); wait for GitLab to return (rejected, blocks M0); copy Cal-ITP code into the repo (rejected: AGPL conveyance).
Consequences: T1 will be BigQuery-dialect SQL, not Postgres. State this in every E1 result. The Cal-ITP dbt project's compile feasibility is an open M1-entry test. If the AGPL pointer-only approach is declined, T1 falls back to sqllineage tests and DataHub goldens only, which are tool-authored and weaker; revisit the M1 exit criteria then.

## ADR-009: Novelty claims after the prior-art pass
Date: 2026-11-29
Status: accepted 2026-12-11 (Asmit: "Accept both"). Levels stay provisional: a full read of OmniMart or another paper can still change them, and any change needs a new ADR
Context: see `PRIOR_ART.md`. New evidence since the first pass: (a) a second lineage benchmark, arXiv 2508.07179, has 1,700 manually annotated lineages from industrial scripts; (b) OpenLineage PR #4480 (AgentAttributionRunFacet) was closed, with maintainers suggesting a community facet; RFC #4484 remains open; (c) the BearingNode lab states that it does not score lineage fidelity against any ground truth, only that events are emitted; (d) the Airflow docs say PythonOperator is a "black box" for lineage.
Decision (proposed):
- N1: keep as **verified-partial**. Say: "a benchmark of captured metadata scored end to end against verified truth", not "first lineage benchmark".
- N2: keep as **verified-partial**. The research gap is capture inside Airflow Python tasks scored against truth; the provider's own docs name this as a limitation.
- N3: **reframe** to N3′: "measured fidelity and attribution accuracy of agent-access lineage against ground truth". The recording itself exists. Level **verified-partial** for N3′ (the lab explicitly does not do the scoring part; full-text confirmation of other work still pending).
- N4, N5: keep as **verified-partial**. Full reads on 2026-11-29: N4's closest work is Liu et al. 2026 (multi-agent shared-memory poisoning, CIs, released benchmark), so N4 must be worded as "propagation of agent-written *data-platform metadata* errors", not "error spread among agents". N5's closest work tests missing descriptions or schema drift, not wrong lineage or classifications.
- No claim reaches `verified-novel`.
Alternatives considered: cut N3 entirely (rejected: the scoring part appears open); keep N3 as written (rejected: contradicted by evidence).
Consequences: PROJECT.md's candidate-novelty list and the pitch must not say "first". Upstream contribution target: OpenLineage RFC #4484 with Tributary evidence (matches PROJECT.md success criteria).

## ADR-010: Hosted open-weight inference (Groq) as an optional backend
Date: 2026-11-29
Status: accepted 2026-12-11 in a stronger form by ADR-015 (Asmit: "we use groq, no ollama"). Points 3 to 5 below stay in force; points 1, 2 and 6 are replaced by ADR-015.
Context: Asmit said the project will use Groq API keys. Facts found on 2026-11-29 (Groq docs pages, read through extraction, not line by line):
- Rate limits page lists per-model limits, for example `openai/gpt-oss-120b`, `openai/gpt-oss-20b` and `qwen/qwen3.8-27b`: 30 requests/min, 1,000 requests/day, 8,000 tokens/min, 200,000 tokens/day; exceeding returns HTTP 429. The page extract did not say which plan these limits belong to or whether a card or billing account is needed, so **"free with no billing" is not confirmed**.
- Models are deprecated often: `llama-3.1-8b-instant` and `llama-3.3-70b-versatile` (2026-08-16), `qwen/qwen3.6-27b` (2026-09-14), `qwen/qwen3-32b` and `llama-4-scout` (2026-07-17), several more earlier in 2026. Preview models can go with short notice. No pinned or dated model versions were found.
- Data: current terms were seen only as search excerpts. They mention an optional zero-data-retention setting for eligible customers; an archived Terms of Use said prompts and outputs are not permanently retained and that customer data is never used for training. Re-read the current Services Agreement before sending anything.
- This machine runs CPU only (no NVIDIA GPU, 15.7 GB RAM), so local models are limited to about 4B parameters. That is a real reason to want a hosted backend.
Why it matters for the project: (1) Rule 7 and reproducibility: a hosted model that is deprecated cannot be re-run, which breaks "every headline number reproduces". (2) Budget: 200,000 tokens/day is about 100 question-answer calls of 2,000 tokens a day, so a 1,000-question arm would take about ten days. (3) Secrets rule 10: keys must never reach the repo, logs or results.
Decision (proposed, if accepted):
1. Add Groq as an **optional** backend behind one provider interface in the agent code; Ollama stays the default and the only backend CI uses.
2. Amend rule 7 to: "No paid APIs or hosting. Models run locally via Ollama, or via a hosted open-weight API only on a free tier with no payment method attached." Asmit edits CLAUDE.md; I do not.
3. Every result bundle records provider, exact model id, date, rate-limit settings and request ids. Headline results need either a local-model run or an explicit "not reproducible after deprecation" label.
4. Keys live only in environment variables or a gitignored `.env`; never pasted in chat, committed, or written into results. I will not create the Groq account or handle the key; Asmit signs up and confirms no payment method is attached.
5. Send only synthetic or public material (Estate metadata, public corpora). No raw Olist review text and nothing from the T1 annotation notes.
6. Not needed before M3 (enrichment agents, gate G20) and M5.
Alternatives considered: stay local-only (reproducible, free, but weak on CPU); rent GPU time (violates rule 7); use a different free hosted provider (not researched).
Consequences: until accepted, nothing in the repo calls Groq. If accepted, ADR-002 gains a "hosted models" row and the deprecation risk is tracked there.

## ADR-011: Learning gates tracked as debt instead of blocking
Date: 2026-12-11
Status: accepted 2026-12-11 (Asmit, in chat: "do the code one by one ... keep track of the unpassed gates, which I'll do later on")
Context: CLAUDE.md rule 1 and ADR-005 make Claude Code stop when a component's gate is open. Asmit wants the build to continue in milestone order while studying the open gates later.
Decision:
1. Claude Code still checks gates before each component, says which are open in one line, then continues.
2. Every piece of work done under an open gate gets a row in the Gate debt table in `docs/LEARNING.md` (date, work, milestone, gates).
3. Milestone order (ROADMAP.md) is unchanged: no milestone starts before the previous one meets its exit criteria. Data-first, preregistration and every other rule are unchanged.
4. Claude Code still does not teach: "why" questions get at most two sentences and a PRIMER.md pointer.
Alternatives considered: keep blocking (rejected by Asmit); drop gates entirely (rejected: loses the record of what is unlearned).
Consequences: Asmit may review code whose concepts Asmit has not yet studied; the debt table shows where. CLAUDE.md rule 1 was reworded to match on 2026-12-11, at Asmit's request ("slightly change the line").
Supersedes: the blocking part of ADR-005 (the teaching split stays).

## ADR-012: Dev-tool pins and how `make` runs on this machine
Date: 2026-12-11
Status: accepted 2026-12-11 (part of the M1 start Asmit asked for; light, MIT-licensed tools; reversible)
Context: `make check` needs a linter, a type checker and a test runner, none of which ADR-002 pinned. `make` is not on Git Bash's PATH, but `mingw32-make` (MSYS2 ucrt64) is. Git warned that files would be checked out with CRLF, which breaks shell scripts and Dags mounted into Linux containers.
Decision:
1. `docs/pins/dev-env.txt` adds pytest 9.2.0, ruff 0.17.6, mypy 2.4.1, types-PyYAML 6.0.12.20261122 and their non-shared dependencies, resolved with `core-env.txt` as constraints and installed into the core environment. ruff and types-PyYAML are the newest releases at least two weeks old (ruff 0.17.7 came out 2026-12-10 and was not taken).
2. Versions live only in `docs/pins/`; `pyproject.toml` declares none (STACK.md's "pyproject / lockfile" wording is satisfied by these files). `make setup` uses `uv pip sync`, which installs exactly the pins and removes anything else.
3. On Windows, run targets as `mingw32-make <target>` from Git Bash. The Makefile sets `SHELL := bash`.
4. `.gitattributes` forces LF in the repository (CRLF only for .bat/.cmd/.ps1).
5. Docker image digests are recorded in `docs/pins/images.txt` at the first verified `make setup`; a changed digest under the same tag fails setup.
Alternatives considered: pin the dev tools in `pyproject.toml` (rejected: two places for versions); take ruff 0.17.7 (rejected: one day old); install GNU make into Git Bash (not needed; mingw32-make works).
Consequences: dev-tool upgrades follow the same ADR rule as other pins.

## ADR-013: Truth manifest structure
Date: 2026-12-11
Status: accepted 2026-12-11 (M1 slice 2; follows DATA.md §3.2 and the accepted spec, ADR-006)
Context: DATA.md §3.2 lists what `truth/manifest.json` contains but not how edges are formed. Two choices change what scoring counts as true.
Decision:
1. **Column edges** come only from `models.yaml` column inputs (plus the key column of each PII table). Each edge carries the output column's transformation type.
2. **Indirect edges** (join keys, filters) point from an input column to the output **table**, not to each output column. E1 scoring will decide whether and how to expand them (for example, OpenLineage `INDIRECT` field transformations) and must say so in its preregistration.
3. **Table edges** come from models (`from`), PII injection, raw load (each raw table from its own source file) and, for files written by single-output tasks, from that task's inputs. A Dag task's input/output lists are kept as task-level truth (`tasks`) and do **not** create table edges: the dbt staging task reads 10 tables and writes 8, and a cross product would invent edges such as `raw.orders -> stg.customers`. The first draft of the generator made exactly that mistake (191 table edges instead of 49); a test now guards it.
4. **PII locations** are the synthetic PII columns and the real free-text columns flagged in `pii.yaml`; propagation follows column edges whose type is in the spec's `carries` list. DQ7 requires every `pii: true` column to be reached from a location and every reached column to be flagged.
5. **Hashes**: `content_sha256` covers everything except the generator block (commit and dirty flag), so DQ11 compares content across commits. The spec hash normalises line endings.
6. Coverage tags (`ol_coverage`) are hypotheses, not truth, and are left out of the manifest.
Consequences: first build 2026-12-11: 29 datasets, 131 column edges, 31 indirect edges, 49 table edges, 9 PII locations, 16 tasks, content hash e5896a45f513e15233bb0129ea4cf5f7cf78421ba6e458262ab7a4d73f53b0e4. The hash changes whenever the spec changes; that is intended.

## ADR-014: Raw layer storage and the data audit's contract
Date: 2026-12-11
Status: accepted 2026-12-11 (M1 slice 3a)
Context: Rule 4 requires raw data stored unchanged with a link to its source. DATA.md §4 says gate failures block.
Decision:
1. **Warehouse service:** Postgres 16.16 by digest in `docker-compose.yml`, bound to 127.0.0.1:54329, trust auth (no password exists, so none can leak), 768 MB memory cap.
2. **Raw tables are all `text`** in declared column order, loaded with `COPY FROM STDIN (FORMAT csv, HEADER true)` from the unmodified file bytes. Casting happens in staging. An unquoted empty field is NULL; quoted empty fields would stay `''` (none exist).
3. **Source link:** `raw._load_log` records table, file, sha256, row count and loader commit per load. The loader refuses a file whose hash or header differs from `sources.yaml`, and refuses a load whose row count differs. Rows carry no per-row offset column, because adding one would change the raw table; the table-to-file link plus DQ2's full round trip is the provenance.
4. **DQ2 is a multiset check:** every source record must be in the warehouse exactly once and nothing else, checked by an order-independent hash (sum of per-record sha256 mod 2^256, plus count). Physical row order is not data: an UPDATE can move a row, and an ordered comparison failed the restored table in the first test design.
5. **`make data-audit` fails while any gate is not built.** DQ1 to DQ7 are built; DQ8 to DQ12 report NOT-BUILT, so the audit fails until M1 adds them (DQ9, DQ10 and DQ12 later still). Rule 2 therefore still forbids using the Estate in any experiment. `--gates` runs a subset for development and writes reports marked `_partial`, which drift comparison ignores.
6. Every report goes to `results/data-audit/` with commit, dirty flag, spec hash, data version hash and per-gate timing.
Consequences: DQ2 takes about 26 s for 1.55 M records (it hashes each record twice); acceptable for a gate that runs per build. A first DQ5 draft used a correlated NOT EXISTS inside FILTER and ran over ten minutes; it is now a hash anti-join (0.4 s), and gate timings are in every report so a slow gate is visible.

## ADR-015: Groq is the only LLM backend; Ollama is dropped
Date: 2026-12-11
Status: accepted 2026-12-11 (Asmit, in chat: "we use groq , no ollama")
Context: ADR-010 proposed Groq as an optional backend beside Ollama. This machine is CPU-only with about 1 GB free RAM during work (ADR-002), so local models were weak. Asmit has now chosen Groq alone.
Decision:
1. All LLM calls (enrichment agents in M3, consumer agents in M5, the Estate's LLM task) go through one provider interface whose only live backend is Groq. Ollama is not installed or used. ADR-001's "local models only" and ADR-002's local-model row are superseded on this point.
2. **Zero cost is still a hard rule:** free tier only, no payment method on the Groq account. ADR-010 found that "free with no billing" was *not* confirmed from Groq's pages; Asmit confirms it when creating the account. If any step asks for a card, stop.
3. **Secrets:** the key is read only from `GROQ_API_KEY` (environment or gitignored `.env`). It is never pasted in chat, committed, logged, or written into results. Claude Code does not create the account or handle the key.
4. **Offline tests and CI** never call the network: they use a stub backend or recorded responses (a fixture file of request hash → response), so `make check` stays free and deterministic.
5. **Reproducibility** (ADR-010 point 3): every result bundle records provider, exact model id, date, temperature, seed (if supported), rate-limit settings and request ids, and keeps every raw response. Groq deprecates models often, so a result whose model is gone is labelled "not re-runnable after deprecation", and its recorded responses are the evidence.
6. **Budget** (ADR-010): about 200,000 tokens per day per model on the limits seen in M0. Experiment sizes in preregistrations must fit that, or say how many days a run takes.
7. **Data sent** (ADR-010 point 5): only synthetic or public material. No raw Olist review text, no T1 annotation notes.
8. The Estate's `llm-task` (pipelines.yaml) calls Groq through the same interface; until a key is present it uses the stub and says so in its output.
Consequences: CLAUDE.md rule 7 now reads accordingly. Nothing calls Groq before M3. The `ollama` client still pinned in `docs/pins/core-env.txt` is replaced by a pinned Groq client in M3 (one pin change, one re-resolve). Model choice is an M3 decision (gate G20) recorded with model id and date.

## ADR-016: Synthetic PII generation and injection
Date: 2026-12-11
Status: accepted 2026-12-11 (M1 slice 3b)
Context: DATA.md §3.1 requires synthetic PII, injected, deterministic, never real. `pii.yaml` names the tables and Faker providers.
Decision:
1. **Per-row seeding:** each row's Faker instance is seeded with sha256(seed | table | id). Values depend only on (seed, table, id, column order, Faker version), not on row order, process, or PYTHONHASHSEED; adding an id never changes another id's row.
2. **Uniqueness:** `unique: true` columns are made unique by visiting ids in sorted order and re-drawing a taken value from sha256(seed | table | id | column | attempt), at most 1,000 attempts, then fail.
3. **Emails use `safe_email`** (example.com/.net/.org, reserved by RFC 2606). Faker's `email` and `company_email` emit real-looking and real domains (seen: viana.net), so a synthetic address could be a real person's inbox.
4. **Faker version is part of the contract:** generation refuses any version other than the one in `pii.yaml`.
5. **Storage:** `pii.*` tables are separate from `raw.*` (raw stays unchanged, rule 4), all `text not null`, primary key on the id, replaced in one transaction per table. `pii._injection_log` records rows, content hash, Faker version, locale, seed and writer.
6. **Checks:** DQ2 (schema, content equals last logged hash), DQ3 (no null or empty), DQ4 (key and unique columns), DQ5 (ids match the source both ways), DQ6 (row counts), and DQ11 (two fresh processes with different PYTHONHASHSEED produce identical manifest and PII hashes, and the warehouse equals a fresh generation).
Consequences: one module (`estate.pii.generate`) serves `make estate` and, in slice 5, the Airflow PII tasks, so both write identical values. DQ11 takes about 25 s because it regenerates 102,536 rows twice.

## ADR-017: dbt models, task SQL, and DQ8 by transactional perturbation
Date: 2026-12-11
Status: accepted 2026-12-11 (M1 slice 4)
Context: T2 truth must be "known by construction and verified by perturbation" (DATA.md §1, §4 DQ8).
Decision:
1. **SQL is hand-written, not generated** from `models.yaml`: the spec gives derivations in words. dbt builds the 15 models `estate_dbt_build` declares (8 staging views, 7 mart tables) with grain tests; `mart.category_daily` (MERGE), `mart.kpi_snapshot` (multi-statement) and `ops.row_count_log` (parameterized insert) are task SQL in `estate/sql` and `estate.tasks`, shared with the slice-5 Dags. `make estate` runs them all without Airflow.
2. **DQ8 runs the real code:** dbt's compiled SQL and the task SQL, in one transaction per perturbation that always rolls back. Every source column the manifest uses is perturbed (not a sample): a value shift on ~1/4 of rows and NULLs on another ~1/8 (skipped for primary keys); categorical columns are shifted once per rotation offset.
3. **Verdict:** a column that changed but is unreachable in the manifest is a missing edge; a column reachable by value edges that never changed is a false edge. Either fails DQ8. Columns with no inputs are not compared. Two unperturbed rebuilds must agree first.
4. **Spec corrections found while implementing** (dated in `models.yaml`): `count(*)` became `count(column)` in three places, because `count(*)` reads no column and the declared edge was false; AOV gained `item_count` as in its metric; a monthly KPI join edge that the SQL never does was replaced by the real month join; `state_gmv_rank` sorts nulls last; `category_daily` is marked as built by its SQL task, not dbt.
Consequences: DQ8 takes about 17 minutes (50 source columns, about 8 s per rebuild; first full pass 2026-12-11). A perturbation can mask a true dependency by coincidence; the two modes and the rotations reduce that, and any remaining false-edge report is investigated, never silenced without a dated note.

## ADR-019: `group_by` indirect dependencies; DQ8 compares column multisets
Date: 2026-12-11
Status: accepted 2026-12-11 (M1 slice 4, from the first full DQ8 sweep)
Context: The first full DQ8 sweep reported 57 disagreements. About 45 came from DQ8 itself: hashes ordered rows by grain, so perturbing a key reordered rows and "changed" every sibling column. The rest were real: GROUP BY and PARTITION BY keys decide which rows are combined (customer_unique_id -> customer_orders.orders_count and the contact-list pick; category_en and purchase_ts -> category_daily sums), and the DATA.md §3.2 taxonomy had no type for that.
Decision:
1. New indirect type **`group_by`** beside `filter` and `join`, used for GROUP BY and PARTITION BY keys that are not already value inputs. Added to customer_orders, customer_contact_list, category_daily and monthly_kpis. DQ7 accepts it.
2. DQ8 hashes each column as a **multiset** (values sorted, row position ignored). Which row a value sits on is row shape, which indirect edges cover; regrouping still changes aggregated or windowed values, so group_by dependencies remain visible.
3. DQ8 does not rerun PII injection, so `pii.*` columns are not DQ8 expectations; DQ2 and DQ11 verify them.
Result: second full sweep PASS (50 source columns, 0 missing, 0 false edges). DATA.md §3.2 should list `group_by` (done in the same change).
Consequences: annotation guidelines (T1) must include group_by edges; the question bank can ask about them.

## ADR-018: Airflow in Docker for the Estate (M1 slice 5)
Date: 2026-12-11
Status: accepted 2026-12-11
Decision:
1. **Image** `tributary-airflow:m1`, built FROM the pinned base digest. It adds Faker 40.63.0 to Airflow's env (no dependencies on Linux) and dbt in its own venv from `docs/pins/dbt-env.txt`, so the 144 verified Airflow pins are untouched. `.dockerignore` admits only the dbt pin file.
2. **Runtime:** `airflow standalone`, LocalExecutor, metadata in a separate `airflow` database on the warehouse server, 3 GB memory cap, UI on 127.0.0.1:8080 only. Mounts: Dags and code read-only, raw files read-only, `datasets/` for events and outputs. **truth/ is never mounted** (rule 6).
3. **Capture:** OpenLineage file transport, appending raw events unchanged to `datasets/events/openlineage.jsonl` (rule 4), namespace `tributary`.
4. **Same code, same data:** Dag tasks call `estate.airflow_support`, which reuses `estate.pii.generate`, `estate.sql` and dbt; the first run's PII hashes equal `make estate`'s.
5. **Choices against the M0 spec, dated in pipelines.yaml or here:** `estate_ingest` is manual (was `@once`, which double-ran with make run's trigger); the black-box PII task uses SQLAlchemy without pandas (pandas adds no lineage behaviour and a large download); `copy_raw` uses server-side COPY from a read-only mount in the warehouse container; the approval task resolves to Reject after 5 minutes with no human, never to Approve.
6. PII tables are created once and then truncated and refilled, because dbt views depend on them.
7. `make run` (tools/run_estate.py) starts services, waits for all Dags to parse without import errors, unpauses, triggers ingest, waits for one finished run of each Dag, and writes `results/runs/<stamp>_<commit>.json`.
Consequences: a full run takes about 7 minutes, 5 of them the approval timeout.

## ADR-020: C3 SQL lineage engine design
Date: 2026-12-11
Status: accepted 2026-12-11 (M2)
Decision: `lineage/engine.py` uses sqlglot 30.35.0 (pinned): parse, qualify against a crawled schema (`lineage/crawl.py`, information_schema), then its own scope traversal. Direct edge type = strongest construct on the path (aggregation > window > conditional > transformation > identity); indirect edges filter / join / group_by from every scope the output reads. PARTITION BY keys are group_by, not value inputs; count(*) reads no column. Handles SELECT, CTAS, INSERT…SELECT, MERGE; other statements raise `Unsupported`. Provenance `parsed-sql`; confidence 0.5 where a table was not in the crawled schema.
Rules were written from the SQL semantics and tested on hand-written SQL only, **not tuned against the T2 manifest**, so scoring C3 in E1 is not contaminated. On the Estate's 15 dbt models and task SQL: 17 statements analysed, 0 failures, 0 warnings (smoke check, no accuracy computed).
Known gaps: Jinja is not rendered (T1 corpus models need compiled SQL first); UNNEST, QUALIFY in BigQuery and dbt macros follow sqlglot's support. Review fix 2026-12-11: columns in subqueries (EXISTS, IN, scalar) now resolve in their own scope and outward; scalar-subquery WHERE columns are filter edges; one edge per (src, dst) with the strongest type.

## ADR-021: C4 lakehouse storage and bitemporal projection
Date: 2026-12-11
Status: accepted 2026-12-11 (M2)
Decision: `lakehouse/store.py` keeps the canonical tables as Apache Iceberg tables (PyIceberg 0.12.0, SQLite catalog, local warehouse under datasets/lakehouse, gitignored) and queries them with DuckDB over Arrow scans. Append-only: closing a fact appends the same key with `valid_to`; current state is a projection (latest recorded row per (src, dst, kind, provenance), kept if valid). Every query takes `as_of`. Provenance and kinds are validated on write; facts with different provenance are never merged. An extra edge kind `lineage_indirect` (column -> dataset, transform_type filter/join/group_by) records ADR-019 indirect edges. Lineage walks are recursive SQL with cycle cut. FileIO is fsspec because PyArrow's IO mangles Windows file URIs.
Loaded today: 364 edges and 226 entities from C3 (`parsed-sql`) and information_schema (`crawled`); no truth/ input.
Known gaps: no compaction or snapshot expiry; search is substring, not ranked full text; OpenLineage events (`extracted-ol`) are not loaded yet (next C4 slice).
Review fix 2026-12-11 (C4): an edge fact is keyed (src, dst, kind, transform_type, provenance), because one column can be both a filter and a join input of the same table. `Lakehouse.sync(source, ...)` makes the current facts from one source equal a given set (append new or changed, close missing, leave unchanged): a second identical load appends nothing. Loader source refs are prefixed `estate:`.

## ADR-022: C5 takes the cut option (plain Python durable steps, not Temporal)
Date: 2026-12-11
Status: accepted 2026-12-11 (M3)
Context: Temporal needs a server binary (the temporalio test environment downloads one at first use). Downloading and running an unreviewed binary unattended is outside what the owner approved for this run, and ROADMAP.md lists this exact cut first.
Decision: `workflows/durable.py` runs named, idempotent steps with a SQLite journal (datasets/workflows, gitignored): per (run id, step) status, attempts, JSON result, error. Retries with exponential backoff; a re-run of the same run id skips completed steps and passes their journalled results on. Crash-resume test kills the process with `os._exit` mid-step and checks the resume re-runs only the unjournalled step. `make ingest` runs crawl -> C3 parse -> lakehouse sync -> OpenLineage load; every step is idempotent (Lakehouse.sync, raw events keyed by sha256).
Consequences: no workflow history UI, no distributed workers, no timers/signals. temporalio stays pinned so the swap can be made later behind the same step functions. Gate G19 is still owed (debt).

## ADR-023: C6 enrichment agents and their evidence trail
Date: 2026-12-11
Status: accepted 2026-12-11 (M3)
Decision: `agents/llm.py` is the one provider interface: `GroqProvider` (httpx, OpenAI-compatible endpoint, json_object mode, reply validated with jsonschema, retry on 429/5xx/invalid JSON, 2.1 s spacing for 30 req/min) and `StubProvider` (deterministic, still schema-validated). No key means a refusal, never a silent fallback. Three agents (PII classifier, description writer, glossary linker) read only crawled columns, declared glossary terms and definitions (links are truth and never loaded), and up to 5 sample values (withheld for Olist review tables). Each suggestion is an `observations` row, provenance `agent-suggested`, with provider, model, prompt hash and request id. `agents/review.py` appends a `human-approved` observation per decision (approve or reject, reviewer required). A name-regex rule baseline is the non-LLM arm of E3.
Status today: rule baseline run once (195 suggestions, unscored). No Groq run: GROQ_API_KEY is not set on this machine. E3 preregistration is a draft; `estate.score.e3` refuses.

## ADR-024: C7 governance and C8 context server
Date: 2026-12-11
Status: accepted 2026-12-11 (M4)
Decision: Propagation (`governance/propagation.py`) starts from declared seeds and the declared carries-list in estate/spec/pii.yaml (the data owner's declaration, not truth) and walks current `lineage_column` edges to a fixed point, keeping the shortest path; a propagated `tagged_as` fact carries the provenance of the lineage it came through and its path in source_ref. Policy (`governance/policy.py`, `policies.yaml`): ABAC, first matching deny wins, default deny. The context service (`context_mcp/service.py`) wraps every tool in policy -> execute -> audit (access_log) -> OpenLineage-shaped run event in raw_events + `accessed_by` edges (provenance `runtime`) -> OTel span (gen_ai.operation.name, gen_ai.tool.name, gen_ai.agent.id, openlineage.run.id); audit rows hold trace and span ids. Denied calls run nothing but leave the same trail. `run_readonly_sql` parses the query with C3 and checks every column read (values, filters, joins) plus every table touched; read-only transaction, 5 s timeout, 200 rows. The MCP layer (`context_mcp/server.py`, mcp 2.3 MCPServer, stdio) is thin; one process per agent, identity from env at launch; spans to results/traces.
Verified 2026-12-11: `python -m tools.mcp_smoke` (external stdio client) answers lineage and SQL questions, is denied a PII read without clearance, and its access appears as accessed_by edges. Propagation scoring vs truth is E5 and stays locked (draft prereg).

## ADR-025: C9 harness design, and an open question on the true-context arm
Date: 2026-12-11
Status: accepted for the harness; the oracle point is OPEN for the owner
Decision: Question bank (`harness/questions/bank.py`) is generated from truth by templates (impact, root_cause, compliance, discovery, definition) with difficulty tags; answers are computed by checkers at grading time and never stored; agents get a prompt file with id and text only. Agents under test (`harness/runner/agent.py`) run as separate processes that install the truth guard first and reach metadata only through their own context server (restricted DB role `agent_ro`). Two agents: a deterministic metadata baseline (no LLM) and a Groq tool-calling agent; an LLM with no tools is the no-context arm. Arms can use a faulted lakehouse copy: the copy is logical (rows re-appended), because Iceberg manifests hold absolute paths and a file copy would share the original's data files. Synthetic fault recipes: drop_edge, false_edge, wrong_type, drop_tag, wrong_tag, stale_definition; seeded; logs stay harness-side. The runner (`harness/runner/experiment.py`) refuses unless the preregistration is registered and committed and the latest full audit passed; it grades in the harness process, computes bootstrap CIs and paired differences (`harness/stats.py`), and writes a bundle (commit, dirty flag, data version, bank hash, config, seeds, tier, raw replies, grades).
DQ9 passes (guard tested by trying; agent_ro cannot read server files, create tables or COPY PROGRAM; no lakehouse fact cites truth; agent-side packages import no truth-side module). DQ10 checks checkers, duplicates, determinism, and requires the seeded 10% human review in docs/annotation/QUESTION_REVIEW.jsonl.
OPEN (owner decides): E2's true-context arm needs an oracle lakehouse built from truth (`harness/oracle.py`), which conflicts with the letter of rule 6. Proposal: allow it only as a registered arm, in its own directory, with answers still computed by checkers and never present as facts. Until decided, E2 cannot run that arm.
Not built: real fault recipes mined from corpus history; consumer access to observations (E4); compaction modes (E6); the "flag inconsistencies" prompt variant (E7).

## ADR-026: The E2 true-context arm is allowed as a narrow exception to rule 6 (resolves ADR-025)
Date: 2026-12-11
Status: accepted. Decided by the model reviewer on the owner's instruction of 2026-12-11 ("Do it yourself
everything"); the owner may reverse it, and E2 must then drop the true_llm arm and H1.
Context: E2's headline hypothesis H1 compares the same LLM agent given true context and captured context. True
context can only come from truth/, which rule 6 forbids agents to read. Dropping the arm removes the headline.
Decision: allow the oracle lakehouse (`harness/oracle.py`) for registered arms only, under these conditions:
1. It is built per run, inside the run's bundle directory, never at the default lakehouse path.
2. It holds context facts only (lineage, tags, glossary links, metric definitions); never the question bank,
   prompts' answers or grades. Checkers still compute answers at grading time in the harness process.
3. Every oracle fact has source_ref `oracle:...`, so DQ9's "no lakehouse fact cites truth" check, run on the
   default lakehouse, stays meaningful and any leak into it is caught.
4. The agent process still runs with the truth guard installed and cannot open truth/ itself.
5. Results from the arm are labelled "true context (oracle)" in every bundle and figure.
Consequence, stated plainly: the oracle graph contains everything the impact, root_cause, compliance and
discovery answers are computed from. That is the point of the arm (an upper bound with perfect metadata), so
its accuracy measures how well the agent uses perfect context, not leakage. Rule 6 holds for every other arm.

## ADR-027: C10 playground ("Proof"): a static metadata snapshot, drawn as two misregistered print plates
Date: 2026-12-12
Status: accepted (model decision on the owner's instruction "do whatever u feel appropriate"); items 1 and 5 superseded by ADR-028 (2026-12-12)
Context: M6 needs a public site that shows what Tributary measured without breaking ADR-007 (no Olist rows), rule 3
(every number traceable) or rule 6 (agents never read truth). Catalog and "context layer" products all draw one
graph and present it as truth, usually as glowing nodes on a dark ground. Tributary's finding is the gap between
two graphs, so the site needs a picture of disagreement, not of a graph.
Decision:
1. Metaphor: an offset-print proof. Truth is printed in blue, captured metadata in fluorescent pink, both with
   multiply blending, so agreement prints dark and disagreement shows as colour. Uncertain agent output is printed
   with degraded ink (an SVG displacement filter scaled by confidence). Paper, crop marks and registration marks
   carry the theme; no gradients, glass or dark glowing networks.
2. Data: `tools/export_web.py` writes an allow-listed snapshot to `web/public/data/`, which is committed so the
   Pages build is reproducible without the warehouse. It holds names, types, row counts, lineage, provenance,
   results with receipts, and a trimmed OpenLineage sample (names, schemas, column lineage; no SQL, statistics or
   run facets). Suggestion bodies keep only their verdict, model and status. `tests/test_export_web.py` guards it.
3. Lineage on the site is the lakehouse's current projection, exactly what E5 scores, and PII propagation applies
   the same carry policy (`estate/spec/pii.yaml`), so every live count on the page reproduces a measured result.
4. Running experiments show progress counts only, never interim accuracy (preregistration hygiene).
5. Stack: Vite, React, TypeScript, hand-written SVG and a web worker; layered layout computed in TypeScript; three
   free font families via @fontsource. No graph or chart library: the graph is small (29 tables, 179 columns),
   and SVG keeps it accessible and printable. This replaces "a WebGL graph library" in ARCHITECTURE.md C10.
Consequence: the site publishes the truth manifest's lineage. Truth was already derivable from the public
`estate/spec`, agents under test have no web access, and rule 6 is about the agent process, so the rule holds;
the cost is that future models may have seen this Estate's lineage in training data. E2-style results on this
Estate should be read with that in mind, and a fresh Estate seed avoids it.

## ADR-028: C10 playground redesign ("Glass Estate"): the warehouse as a glossy 3D object, the catalog as a lens
Date: 2026-12-12
Status: accepted (owner chose this direction and three.js when the "Proof" design was rejected as generic)
Supersedes: ADR-027 items 1 (print-proof metaphor) and 5 (SVG only, no WebGL). Items 2–4 and the consequence stand.
Context: the owner reviewed the "Proof" site and rejected it as generic. They asked for something bright, glossy and
tactile that reads as a new way of looking at metadata, and explicitly not the dark-mode developer-tool look.
Decision:
1. One real-time 3D object is the page. Each table is a rounded slab, coloured by schema (raw porcelain, PII orange,
   staging pearl, marts black gloss, ops chrome), standing on a bright studio floor with soft shadows. Each true
   column flow is a glass fibre between column ports on the slabs. Indirect flows (filters, group-bys) are dotted.
2. What a capture source recorded fills the fibre's core: cobalt for recorded and true, pink for recorded but false.
   A draggable holographic lens shows the Estate as the catalog believes it to be: inside it, unrecorded flows vanish.
   PII spreads as orange light that turns cobalt where the chosen lineage arm would let governance follow it.
3. Scrolling directs one shared scene through five chapters (cover, run replay, capture source, SQL x-ray, PII
   blast radius); text sits on it in white cards. The remaining sections (fact stack, agents, E2 status, survey,
   method) are on a paper sheet that slides over the stage, and the renderer pauses once the sheet covers it.
4. Stack: three.js (MIT, ~170 KB gzipped) with custom shaders. Per-fibre state lives in one data texture, so source
   switches, replay and PII spread change no geometry. Without WebGL the page says so and every control still works.
   Reduced motion snaps the camera and finishes the replay at once.
Alternatives considered: keep SVG and restyle it (rejected by the owner as still generic); a graph library such as
a force layout in WebGL (the usual glowing-network look the owner ruled out, and layout that changes between visits).
Consequences: the site needs WebGL2 for the full experience and weighs ~210 KB gzipped of script. Slab and fibre
positions come from the lineage depth, so the layout is the same on every visit and the same for every reader.

## ADR-029: C10 playground as a product: inspector, search, scoreboard, and a dark theme
Date: 2026-12-12
Status: accepted (owner asked for better navigation, a dark mode and a product angle on top of ADR-028)
Context: the Glass Estate told the story but gave a visitor no way to ask their own question of it, and no clear next
step. Benchmark sites that people return to (ARC Prize, SWE-bench) lead with a scoreboard, let visitors try a task,
and say how to take part.
Decision:
1. Table inspector: clicking any slab, or choosing a table or column in search, opens a panel that frames the table in
   3D and shows what each capture source knows about flows into it, per-column status, and impact analysis ("if this
   column changes, what breaks?") as truth against OpenLineage and parsed SQL. State is in the URL (`?table=&col=`).
2. Search (Ctrl/⌘ K, `/`): every chapter, table, column and action in one box; personal-data columns are marked.
3. Scoreboard: each lineage source (OpenLineage, parsed SQL, parsed SQL with E5's faults, none) scored in the browser
   from the snapshot; the OpenLineage and personal-data figures carry E1 and E5 receipts and reproduce them exactly.
   It is followed by how the harness works and three ways to use it (score a catalog, survey a log, reproduce).
4. Dark theme ("graphite studio"): the same objects under a low key light; follows the system setting until the
   visitor picks one (`T`), set before first paint so there is no flash. The 3D scene switches with it.
5. Navigation: chapters are grouped into the story (3D) and the evidence (sheet), a progress line sits under the nav,
   a "next" pill moves through the story, and `?` lists the shortcuts.
Consequences: computed-in-browser scores are labelled as such and tied to the manifest hash; nothing on the page is a
new measurement.
