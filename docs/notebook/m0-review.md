# M0 exit review (2026-11-30)

ROADMAP exit criteria for M0: "Every novelty claim upgraded or cut; every source carded or dropped; spec reviewed."
Verdict: **M0 is not closed.** Criteria 1 and 2 are met in a provisional form; criterion 3 needs you.

## 1. Every novelty claim upgraded or cut: met, provisionally
| Claim | Level now | Basis |
|---|---|---|
| N1 benchmark with ground truth | verified-partial | OmniMart (abstract only; paywalled) and a 1,700-lineage manually annotated set (read). Ours differs in how truth is made and what is scored |
| N2 runtime lineage for Python tasks | verified-partial | Vamsa (static) and noWorkflow (runtime) read; neither emits OpenLineage from Airflow or scores against a truth manifest |
| N3 agent access as lineage | exists, reframed to N3' (verified-partial) | OpenLineage RFC #4484, PR #4480, and a reference implementation that says it does not score against ground truth |
| N4 error spread among agents | verified-partial | Closest: Liu et al. 2026 (multi-agent shared-memory poisoning). Wording must say agent-written data-platform metadata |
| N5 cost of metadata error | verified-partial | BIRD descriptions, EvoSchema: missing descriptions and schema drift, not wrong lineage |
- Nothing reached `verified-novel`; PROJECT.md says so and forbids "first".
- Why provisional: OmniMart is unread beyond its abstract; Dr.Spider's taxonomy is unread; other papers were read as extracts, not line by line. Levels change if a full read contradicts them.

## 2. Every source carded or dropped: met, with gaps that block use
| Source | Outcome |
|---|---|
| Olist | **Carded and profiled.** Files hashed, schema, row counts, keys, orphans, null rates measured |
| GitLab analytics | **Dropped** (unavailable) |
| cal-itp/data-infra | Carded, cloned (commit 987ba6e), operator counts mined. Pointer-only (AGPL), ADR-008 |
| mozilla/bigquery-etl | Carded; MPL-2.0 read; not cloned |
| DataHub goldens | Carded; not downloaded; needs audit before it counts as T1 |
| sqllineage tests | Carded; not downloaded; format not yet inspected; needs audit |
| Airflow example Dags | Carded; not downloaded or mined |
| TPC via DuckDB | Carded; **EULA unread** (behind a form I will not accept for you); use deferred to M2 |
| Faker | Carded; pinned; verified installed |
| NYC TLC | **Deferred** (cut-order item 4); no card, so unusable |
| Spider / BIRD | **Deferred** to M3/M5; question styles only |
| SDSS query logs | **No usable log found**; query logs will be simulated and labelled T2-sim |
- Gap: DQ1 needs a sha256 for raw files, and these cards still have PENDING fields because nothing has been downloaded: sqllineage, DataHub, Airflow examples, Mozilla, TPC (and the Cal-ITP tarball hash). Rule 2 ("data first") means none of them may be used until its card is complete. That is fine for M0 and a to-do for M1/M2.

## 3. Spec reviewed: not met
- `estate/spec/` is drafted (6 files, 16 models, 106 columns, 7 Dags, 16 tasks). My scripted reference check passes (no dangling inputs, glossary links, metric links or pipeline tables; model order respects dependencies).
- That is not a review. Needs from you: (a) read `metrics.yaml` and accept or change the five metric definitions (GMV excludes freight and canceled/unavailable orders; AOV excludes orders with no items; late rate excludes undelivered; repeat uses customer_unique_id; review score averages reviews not orders); (b) read `models.yaml` for anything unrealistic; (c) confirm the PII plan in `pii.yaml` (pt_BR, seed 20260101).
- Not done and not required for M0, but required for M1: the generator, DQ7 as a real gate, DQ8 perturbation tests, a mined operator mix (`mix.yaml` has no weights).

## ADRs
Accepted: 001, 002, 003, 004, 005, 007, 008. Still proposed: 006 (spec), 009 (novelty), 010 (Groq). 010 does not block M1 (not needed before M3).

## What blocks M1
CLAUDE.md rule 1: before building a component, every gate for it must be `passed`. Open M1 gates: **G02, G03, G04, G06, G07, G08, G09, G10, G11**. I will not start M1 work until you study them in PRIMER.md and mark them passed. By component (ARCHITECTURE.md): C1 Estate needs G01 (passed), G02, G03, G04, G09; C2 Capture needs G05 (passed), G06, G07, G08; E1 scoring and annotation need G10 and G11. A sensible order is G02, G03, G04 and G09 first (Estate), then G06 to G08 (capture), then G10 and G11.
Other M1 prerequisites: initialise git (this folder is not a repository, and `.gitignore` already covers data, venvs and keys); write the E1 preregistration in `docs/experiments/` before any run (rule 8); the annotation guidelines (`docs/annotation/GUIDELINES.md`) before any labelling.

## Risks to watch
- **T1 corpus** is the schedule risk: BigQuery-dialect SQL (not Postgres), dbt/Jinja compile feasibility untested, and the DataHub and sqllineage expected outputs are tool-made, so they need re-annotation.
- **Environment:** slow downloads from GitHub and PyPI (tens to hundreds of KB/s), about 1 GB of RAM free during most work, CPU-only local models. Close apps before Docker runs.
- **Reproducibility:** hosted models get deprecated; stay local unless ADR-010 is accepted with its safeguards.

## Status line
On track (M0 plan was 1 to 2 weeks and the work is done in days), blocked only on you: spec review, ADR decisions, and the nine M1 gates.

## Housekeeping
Docker Desktop is still running; `.venvs/core` is an empty leftover from the stalled first install; an old stalled `uv` process may still be running.
