# ARCHITECTURE.md

## 1. End-to-end flow (one run)
1. `make estate`: the generator reads `estate/spec/`, loads real raw data, injects synthetic PII, writes Dags and dbt models, emits `truth/manifest.json`, and runs DQ gates.
2. `make run`: Airflow runs the Dags. The OpenLineage provider sends events to the Tributary receiver. Runtime hooks capture Python-task reads and writes. Simulated or real query logs land in `raw/query_logs/`.
3. Ingestion workflows (Temporal) crawl schemas, parse SQL and query logs, and append facts with provenance to the Iceberg lakehouse.
4. Enrichment agents propose descriptions, PII tags and term links; a human approves some in the review queue.
5. Governance propagates classifications along lineage and loads policies.
6. The harness asks consumer agents questions through the MCP context server. Every tool call is policy-checked, traced (OTel) and recorded as lineage.
7. `make score` compares lineage, tags, agent answers and leaks against truth. Results go to `results/` with full provenance.
8. Recorded runs and results export to the static playground.

## 2. Components
Each component lists: purpose, build, interfaces, required gates (see LEARNING.md), done-when.

### C1 Estate — gates G01 G02 G03 G04 G09
- Purpose: a company on real data with known truth.
- Build: spec format (YAML) for tables, columns, keys, PII, terms, metrics, pipelines; generator producing Airflow Dags, dbt models, synthetic PII, truth manifest; operator mix weighted from the mined corpus.
- Pipelines must include: SQL operators, dbt, PythonOperator/@task with pandas, Bash, dynamic task mapping, Asset-triggered Dags, one human-approval step, one LLM task (local model).
- Done when: one command builds; Dags run green; DQ1–DQ8 and DQ11 pass.

### C2 Capture — gates G05 G06 G07 G08
- Receiver: HTTP endpoint compatible with the OpenLineage HTTP transport (`POST /api/v1/lineage`). Validates against the OpenLineage JSON schemas; stores every raw event unchanged with an ingest id; idempotent on (runId, eventType, eventTime, producer); tolerates out-of-order and duplicate events; unknown facets preserved.
- Runtime capturer: wrappers around pandas and DuckDB read/write entry points, active only inside Airflow tasks; emits its own OpenLineage events with a custom facet marking `capture: runtime`. Overhead measured.
- Query-log extractor and schema crawler (Postgres `information_schema`).
- Done when: every Estate run yields raw events, runtime events and crawled schemas, all hash-linked.

### C3 Lineage engine — gates G12 G13 G14
- Column lineage from Postgres SQL using sqlglot parse → qualify (with crawled schema) → scope traversal → edges with transformation types and per-edge confidence.
- Also parses T1 corpus dialects (read-only) for E1.
- Done when: scored on T1 (annotated) and T2 (manifest) SQL with per-construct breakdown.

### C4 Metadata lakehouse — gates G15 G16 G17 G18
- Storage: Apache Iceberg via PyIceberg, SQLite catalog, local warehouse directory. Queries via DuckDB.
- Append-only tables (see §3). Current state = latest valid fact per key (a projection). Time travel = Iceberg snapshot or `recorded_at` filter; `valid_from/valid_to` for when the fact was true in the Estate.
- Python API: `append_facts`, `lineage(node, direction, depth, as_of)`, `search(query, as_of)`, `facts_for(entity, as_of)`.
- Done when: "downstream of X as of T, with provenance" answers correctly against truth.

### C5 Ingestion workflows — gate G19
- Temporal workflows for crawl, parse and ingest; activities idempotent; crash-resume test.
- Cut option: plain Python with retries and checkpoints (record as ADR if cut).

### C6 Enrichment agents — gates G20 G21 G22
- Agents: description writer, PII classifier, glossary linker. Groq free tier through one provider interface (ADR-015); JSON-schema-constrained outputs; stub backend offline.
- Writes are facts with provenance `agent-suggested` plus model, prompt hash, confidence. Review queue (CLI first, web later) turns them into `human-approved` or `rejected`.
- Done when: precision/recall per agent vs truth on T2, with calibration plot.

### C7 Governance — gates G23 G24
- Propagation of classifications along column lineage, configurable by transformation type (e.g. aggregations stop propagation).
- Policy decision point: ABAC rules (subject attributes, resource tags, action) evaluated per request; audit log of every decision.
- Done when: propagation precision/recall vs truth; policy unit tests; audit complete.

### C8 Context MCP server — gates G25 G26
- Tools (initial): `search_assets`, `get_lineage`, `get_asset`, `get_definition`, `get_classifications`, `run_readonly_sql`, `record_observation`.
- Every call: policy check (C7) → execute → audit → emit lineage event attributing access to the calling agent → OTel span with GenAI attributes. Span id and lineage run id are cross-linked.
- Done when: an external MCP client can answer questions; its own access appears in the lineage graph.

### C9 Simulation harness — gates G09 G10 G11 G27 G28 G29 G30
- Question bank from truth with checkers; fault injector (real and synthetic recipes); experiment runner with arms; scoring; statistics; result bundles.
- Agents under test run in a separate process with no filesystem access to `truth/` (DQ9).
- Done when: E1–E7 run from preregistration files and produce result bundles.

### C10 Playground — gate G31
- Static site (Vite + React + three.js, ADR-027/028/029; light and dark themes, table inspector with impact analysis, ⌘K search, scoreboard, a live readout on the catalog lens, a scrubbable run timeline, per-arm progress for running experiments, a share card that doubles as the no-WebGL poster, hover any fibre to read that flow and whether the catalog recorded it, adaptive resolution; three.js loads as its own chunk after the text; each lineage source has one identity colour shared by the 3D fibres, selectors and the ranked leaderboard; six-item product nav with a tour dock for the story chapters; one palette, Graphite Volt, is defined as CSS tokens that the 3D scene also reads; the leaderboard has tabs for lineage sources and metadata-writing agents; a quickstart and FAQ) built from the metadata snapshot `tools/export_web.py` writes to `web/public/data/`. A 3D "Glass Estate" (tables as slabs, true column flows as glass fibres, captured flows lit) carries the run replay, capture-source lens, SQL x-ray and PII blast radius with E5's fault dial; a paper sheet below holds the fact stack with time scrub, calibration, experiment status, bring-your-own OpenLineage survey (parsed in a web worker, nothing uploaded), method and receipts.
- Deployed on GitHub Pages by `.github/workflows/pages.yml`; `make web` exports and builds locally.

## 3. Canonical model (Iceberg tables)
All tables append-only. Every row has `recorded_at`, `source_ref` (raw file/offset or event id) and `provenance`.

- `raw_events(ingest_id, received_at, producer, event_type, run_id, payload_json, sha256)`
- `entities(entity_id, kind, qualified_name, attrs_json, valid_from, valid_to, recorded_at, provenance, source_ref)`
  kinds: dataset, column, job, run, dashboard, term, metric, classification, agent, policy
- `edges(edge_id, src_id, dst_id, kind, transform_type, confidence, valid_from, valid_to, recorded_at, provenance, source_ref)`
  kinds: lineage_table, lineage_column, has_column, tagged_as, linked_term, accessed_by, produced_by
- `observations(obs_id, agent_id, entity_id, kind, body_json, confidence, recorded_at, provenance)`
- `access_log(access_id, agent_id, tool, resource_id, decision, policy_ids, otel_trace_id, otel_span_id, lineage_run_id, ts)`

Naming: datasets use OpenLineage naming (`namespace` like `postgres://host:5432`, `name` like `db.schema.table`); columns are `<dataset>.<column>`. One normaliser module; every component uses it.

## 4. Repository layout
```
tributary/
  CLAUDE.md  PRIMER.md  Makefile  pyproject.toml
  docs/  (this folder)
  estate/      spec/ generator/ dags/ dbt/
  raw/         (gitignored, hashed; recreated by scripts)
  truth/       (generated; read-only to agents)
  capture/     receiver/ runtime/ querylog/ crawler/
  lineage/     sqlglot engine
  lakehouse/   schemas/ writer/ queries/ search/
  workflows/   temporal/
  agents/      enrichment/ consumers/
  governance/  propagation/ policy/ audit/
  context_mcp/
  harness/     questions/ faults/{real,synthetic}/ runner/ scoring/ stats/
  results/     (bundles: data, config, commit, seeds, model, tier)
  web/
  tests/
```

## 5. Cross-cutting
- Config: one `tributary.toml`; no hidden defaults.
- Logging: structured JSON; every run has a run id threaded through all components.
- Testing: offline unit tests per component; integration test runs a 3-Dag mini Estate end to end in CI.
