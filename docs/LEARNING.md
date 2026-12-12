# LEARNING.md — gate protocol and ledger

## Protocol
- Concepts live in `PRIMER.md`, one section per gate (G01–G32). Asmit studies a gate there (pasting it into any chat model is fine), then marks it `passed` here.
- Claude Code builds. Before starting a component, Claude Code checks the component's gates (ARCHITECTURE.md). If any is not `passed`, it stops and replies with one line naming the gate. No long explanations in the coding session.
- During a build, if Asmit asks "why" about a core concept, Claude Code answers in at most two sentences and points to the gate section.
- A gate is `passed` when Asmit can answer the gate's self-check questions in PRIMER.md without notes. Optional: write a 5-line note in `docs/notebook/gates/Gxx.md`.
- Revisit: when a milestone review shows confusion, the gate goes back to `review`.
- Gate debt (ADR-011, 2026-12-11): Asmit chose to keep building while some gates are open. Work done under an open gate is logged in the Gate debt table below. A debt row is cleared when its gate is marked `passed`.
## Ledger
| Gate | Name | Milestone | Status | Date |
|---|---|---|---|---|
| G01 | Data platforms & orchestration | M0 | passed | 2026-11-29 |
| G02 | Airflow 3 architecture | M1 | passed | not recorded |
| G03 | Airflow authoring | M1 | passed | not recorded |
| G04 | Data modelling & dbt | M1 | open | |
| G05 | Lineage fundamentals | M0 | passed | 2026-11-29 |
| G06 | OpenLineage spec | M1 | open | |
| G07 | Ingestion engineering | M1 | open | |
| G08 | Python runtime instrumentation | M1 | open | |
| G09 | Data quality engineering | M1 | open | |
| G10 | Annotation & agreement | M1 | open | |
| G11 | Graph evaluation metrics | M1 | open | |
| G12 | SQL front-end compilation | M2 | open | |
| G13 | Name resolution & scopes | M2 | open | |
| G14 | Column lineage derivation | M2 | open | |
| G15 | Table formats & Iceberg | M2 | open | |
| G16 | Logs, event sourcing & bitemporality | M2 | open | |
| G17 | Graph queries in SQL | M2 | open | |
| G18 | Search basics | M2 | open | |
| G19 | Durable execution & Temporal | M3 | open | |
| G20 | Local LLMs & structured output | M3 | open | |
| G21 | Human-in-the-loop & provenance | M3 | open | |
| G22 | Classifier evaluation & calibration | M3 | open | |
| G23 | Classification propagation | M4 | open | |
| G24 | Access control | M4 | open | |
| G25 | Model Context Protocol | M4 | open | |
| G26 | OpenTelemetry & GenAI conventions | M4 | open | |
| G27 | Agent evaluation design | M5 | open | |
| G28 | Statistics for evaluation | M5 | open | |
| G29 | Fault injection & robustness | M5 | open | |
| G30 | Context engineering & compaction | M5 | open | |
| G31 | Visualization & client-side processing | M6 | open | |
| G32 | Research writing & reporting | M6 | open | |


## Gates due
Gates the current milestone needs that are not yet `passed`. Updated whenever a milestone starts or a gate is marked.
- **M1 (current, started 2026-12-11):** G04 Data modelling & dbt, G06 OpenLineage spec, G07 Ingestion engineering, G08 Python runtime instrumentation, G09 Data quality engineering, G10 Annotation & agreement, G11 Graph evaluation metrics.
- Suggested order, following the M1 build order: G04 and G09 (Estate generator and DQ gates come first), then G06 to G08 (capture), then G10 and G11 (annotation and E1 scoring).

## Gate debt
Work Claude Code did while a required gate was open (ADR-011). Newest last.
| Date | Work | Milestone | Open gates it needed |
|---|---|---|---|
| 2026-12-11 | M0 spec review of `estate/spec/` (C1 Estate) and mechanical spec fixes; see `docs/notebook/2026-12-11-spec-review.md` | M0 | G04, G09 |
| 2026-12-11 | Applied spec decisions D1 to D8, added `mart.kpi_snapshot` and `ops.row_count_log`, wrote `spec_reference_check.py` | M0 | G04, G09 |
| 2026-12-11 | M1 slice 1: `make setup` / `make check`, `tools/setup_env.py`, `estate/checks/spec_refs.py` with tests | M1 | G04, G09 (spec check is C1); setup itself needs no open gate |
| 2026-12-11 | M1 slice 2: truth manifest generator (`estate/generator/manifest.py`), DQ7 manifest validity, DQ11 manifest determinism | M1 | G04, G09 |
| 2026-12-11 | M1 slice 3a: Postgres service, lossless raw load, DQ1 to DQ6 audit on raw | M1 | G04, G07, G09 |
| 2026-12-11 | M1 slice 3b: deterministic synthetic PII generator and injection, PII DQ checks, DQ11 for manifest and PII | M1 | G04, G09 |
| 2026-12-11 | M1 slice 4: dbt models, task SQL, DQ8 perturbation testing | M1 | G04, G09 |
| 2026-12-11 | M1 slice 5: Airflow image, seven Estate Dags, make run, OpenLineage event capture | M1 | G06, G07, G08 |
| 2026-12-11 | M2 C3: SQL column-lineage engine (sqlglot) | M2 | G12, G13, G14 |
| 2026-12-11 | M2 C4: Iceberg metadata lakehouse (PyIceberg, SQLite catalog, DuckDB queries) | M2 | G15, G16, G17, G18 |
| 2026-12-11 | M3 C5: durable ingestion workflow (cut: plain Python, ADR) | M3 | G19 |
| 2026-12-11 | M3 C6: enrichment agents (Groq provider, stub offline) | M3 | G20, G21, G22 |
| 2026-12-11 | M4 C7: propagation and ABAC policy decision point | M4 | G23, G24 |
| 2026-12-11 | M4 C8: context MCP server with audit, lineage and OTel | M4 | G25, G26 |
| 2026-12-11 | M5 C9: question bank, isolation, faults, runner, stats | M5 | G09, G10, G11, G27, G28, G29, G30 |
| 2026-12-12 | M6 C10: metadata exporter, "Proof" playground, Pages workflow | M6 | G31 |
| 2026-12-12 | M6 C10: "Glass Estate" 3D redesign (three.js, shaders) | M6 | G31 |
| 2026-12-12 | M6 C10: inspector, search, scoreboard, dark theme | M6 | G31 |
| 2026-12-12 | M6 C10: lens readout, run timeline, E2 arm progress, share card | M6 | G31 |
| 2026-12-12 | M6 C10: fibre hover, phone framing, adaptive quality, contrast | M6 | G31 |
| 2026-12-12 | M6 C10: final audit (claims, faults, focus, bundle split) | M6 | G31 |
| 2026-12-12 | M6 C10: Midnight cobalt theme, Bricolage type, live run events | M6 | G31 |
| 2026-12-12 | M6 C10: source identity colours, leaderboard, grouped nav, tour dock, product footer | M6 | G31 |
| 2026-12-12 | M6 C10: Graphite Volt palette (tokens drive page and 3D), leaderboard tabs, quickstart, FAQ, share card | M6 | G31 |
| 2026-12-12 | M6 C10: phone menu, search highlighting, fact timeline, cover readout, keyboard tabs | M6 | G31 |
