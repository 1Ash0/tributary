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


## Gate debt
Work Claude Code did while a required gate was open (ADR-011). Newest last.
| Date | Work | Milestone | Open gates it needed |
|---|---|---|---|
| 2026-12-11 | M0 spec review of `estate/spec/` (C1 Estate) and mechanical spec fixes; see `docs/notebook/2026-12-11-spec-review.md` | M0 | G04, G09 |
| 2026-12-11 | Applied spec decisions D1 to D8, added `mart.kpi_snapshot` and `ops.row_count_log`, wrote `spec_reference_check.py` | M0 | G04, G09 |
