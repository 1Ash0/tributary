# DATA.md — data strategy and quality gates

Data quality was the weak point of earlier projects. In Tributary, data is the product. Read this whole file before writing any code that creates, loads, labels or scores data.

## 1. Truth tiers
Every dataset, label, question and result carries exactly one tier. Tiers never mix silently inside one number.

| Tier | Name | What it means | Allowed in headline results? |
|---|---|---|---|
| T1 | real-annotated | Real code or SQL from real projects, with truth labelled by a human under the annotation protocol (§5) and audited | Yes |
| T2 | real-derived | Real public data and schemas, pipelines written for the Estate, truth known by construction **and** verified by perturbation testing (§4, DQ8) | Yes |
| T3 | real-perturbed | T1 or T2 with injected faults; prefer faults mined from real project history (§3.4) | Yes, for fault experiments only |
| T4 | synthetic | Generator-only data or code, for scale and stress tests | Never |

Rule: if a result mixes tiers, report it per tier.

## 2. Sources
Status column: `verified` means checked during design; `verify-M0` means availability, license and terms must be confirmed in M0 and recorded in a data card before use. Never use a source whose card is missing.

| Source | Role | Tier | Status |
|---|---|---|---|
| GitLab Data Team `analytics` repo (gitlab.com/gitlab-data/analytics), public, MIT per GitLab | Real dbt models and real Airflow Dags as a static corpus: SQL lineage truth (annotated subset), real operator mix, real schema-change history from git | T1, T3 | **UNAVAILABLE as of 2026-11-29** (sign-in wall; 404 when logged in). Replacement proposed in ADR-008: cal-itp/data-infra (AGPL, pointer-only) and mozilla/bigquery-etl, both BigQuery-dialect. See `data_cards/` |
| `reata/sqllineage` test suite, MIT | SQL statements with expected table/column lineage, written by humans | T1 (after audit) | verified exists; confirm license, extract format in M0 |
| Olist Brazilian E-Commerce dataset (Kaggle) | The Estate's core company: ~100k real orders, customers, sellers, products, payments, reviews | T2 | verify-M0 (license, download terms) |
| NYC TLC trip records | Optional second domain (logistics) for scale and Asset-triggered Dags | T2 | **deferred (M0 review 2026-11-29)**: no card, so it must not be used. It is item 4 in the ROADMAP cut order. NYC.gov terms-of-use page was not read. Card it only if the second domain is revived |
| TPC-H and TPC-DS generators and query sets (via DuckDB extensions) | Complex benchmark SQL for the lineage engine; never publish "TPC results" | T2 | verify-M0 (extension availability, TPC terms) |
| Apache Airflow example Dags (Apache-2.0) | Realistic operator usage patterns | T1 corpus | card drafted (`airflow-example-dags.md`); license from GitHub metadata, not yet downloaded or mined |
| Spider / BIRD text-to-SQL sets | Question styles for the discovery question bank | style only | **deferred to M3/M5** (question bank). Both sites state CC BY-SA 4.0 (seen in search excerpts only). A VLDB paper reports high annotation error rates in BIRD Mini-Dev and Spider 2.0-Snow, so use question styles only, never their answers. Card when needed |
| Public SQL query logs (e.g. SDSS SkyServer) | Real query-log lineage input | T1 if usable | **none usable found in M0**: SDSS shows a live SQL search tool and papers about its logs, but no downloadable log was located. Decision: query logs are simulated and labelled T2-sim (the fallback this row already names) unless a log is found before M2 |
| Faker | Synthetic PII injected into real records | marks columns synthetic | verified widely used; record version |

## 3. How each data asset is built

### 3.1 The Estate (core company = Olist)
- Load raw Olist CSVs unchanged into `raw/` (lossless, hashed).
- Inject synthetic PII (names, emails, phones, street addresses) into customer and seller records with Faker, using a fixed seed. Record every injected column in the truth manifest as `pii: true, origin: synthetic`.
- Pipelines (Dags + dbt models) are written from a spec in `estate/spec/`. The spec is the source of truth; the truth manifest is generated from it.
- Operator mix is weighted by the real distribution mined from the GitLab and Airflow example corpora (§3.3), so the Estate looks like real pipelines, not a demo.
- Glossary terms and metric definitions (GMV, AOV, late delivery rate, repeat purchase rate, review score) are written as SQL definitions and stored in truth.

### 3.2 Truth manifest
`truth/manifest.json`, generated, never hand-edited. Contains:
- table-level and column-level lineage edges, each with transformation type (`identity`, `transformation`, `aggregation`, `filter`, `join`, `window`, `conditional`); indirect edges (`filter`, `join`, `group_by`, ADR-019) record columns that shape which rows exist or are combined
- PII locations and their propagation targets
- glossary term → column links
- metric definitions as SQL
- for each Dag task: true inputs and outputs
- a content hash and the generator commit hash

### 3.3 Real corpora mining
- Clone the GitLab analytics repo at a pinned commit. Record the commit hash in the data card.
- Extract operator usage counts from its Dags and from Airflow example Dags. Store as `data/corpus/operator_mix.json`.
- Select an annotation sample of dbt models (stratified by complexity: CTE count, join count, presence of window functions). Feasibility check in M0: can models be compiled to plain SQL offline? If not, annotate Jinja-free models only and record the selection bias in the card.

### 3.4 Real schema-change history (for T3 faults)
- Mine the git history of the pinned corpus for real changes: column renames, drops, type changes, model splits.
- Turn each into a reproducible fault recipe in `harness/faults/real/`. Synthetic faults go in `harness/faults/synthetic/` and are labelled separately.

### 3.5 Question banks
- Generated from the truth manifest by templates, then reviewed. Categories: impact, root cause, discovery, compliance, definition.
- Each question has a programmatic checker that computes the correct answer from truth, never a hand-typed answer.
- Difficulty tags: hop count, number of operator types crossed, presence of aggregation.

## 4. Quality gates (`make data-audit`)
All gates must pass before any experiment runs. Failures block, they don't warn.

| Gate | Check |
|---|---|
| DQ1 provenance | Data card exists with source URL, license, retrieval date, version or commit, sha256 of raw files |
| DQ2 schema | Loaded tables match declared schemas (pandera or equivalent) |
| DQ3 completeness | Null rates within bounds declared in the card |
| DQ4 uniqueness | Declared keys are unique |
| DQ5 referential integrity | Declared foreign keys resolve; orphan rate reported |
| DQ6 distribution sanity | Row counts, ranges and date spans within card bounds; drift vs previous build reported |
| DQ7 manifest validity | Every truth edge references an existing column; no dangling PII or term links; table graph acyclic |
| DQ8 truth verification | **Perturbation testing**: for sampled source columns, change values (or plant sentinel rows) and re-run the affected tasks; a downstream column is a true dependent iff its output changes. Disagreements with the manifest block the build until resolved |
| DQ9 truth isolation | Agent processes cannot read `truth/`; a test tries and must fail |
| DQ10 question bank | Every question has a checker; checkers pass on truth; no duplicates; 10% human-reviewed sample logged |
| DQ11 determinism | Same seed and inputs produce identical hashes for Estate data, manifest and question bank |
| DQ12 annotation quality | T1 labels meet the agreement thresholds in §5 |

DQ3 to DQ6 also cover the derived layer (staging and marts): exact null counts, declared grains, foreign keys between
marts, exact row counts, row rules with pinned exceptions, and reconciliations that pin metric definitions across
tables. Declarations: `estate/checks/derived.yaml`; card: `docs/data_cards/estate-derived.md`. DQ11 rebuilds the
derived layer twice in a scratch database (ADR-027).

## 5. Annotation protocol (T1)
- Guidelines in `docs/annotation/GUIDELINES.md`, written before labelling starts. Include worked examples and edge cases (`SELECT *`, CTE shadowing, `CASE`, window functions, `MERGE`).
- Unit of annotation: one column-level lineage edge with transformation type.
- Model pre-labelling is allowed only as a suggestion; every item is human-verified and tagged `model-prelabelled` or `human-only`. Pre-label precision is measured and reported.
- Agreement: double-annotate at least 20% of items. Prefer a second person. If none is available, re-annotate blind after at least 14 days and report it as intra-rater agreement, clearly labelled.
- Thresholds: edge-set F1 between passes ≥ 0.90; Cohen's kappa ≥ 0.80 on transformation types. Below threshold, revise guidelines and re-annotate.
- Every disagreement and its adjudication goes in `docs/annotation/ADJUDICATION.md`.

## 6. Data cards
One per dataset in `docs/data_cards/<name>.md`: source, license, retrieval date, version or commit, hashes, schema, row counts, null-rate bounds, known biases, tier, what it may and may not be used for.

## 7. What never happens
- Real personal data. Hand-edited truth. Results without tier labels. Data used before its card exists. Scraping anything whose terms forbid it.
