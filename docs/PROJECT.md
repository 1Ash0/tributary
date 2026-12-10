# PROJECT.md — Tributary

## Thesis
Organisations are starting to let AI agents act on data-platform metadata (lineage, classifications, glossary terms, metric definitions) as if it were ground truth. That metadata is produced by imperfect extractors, crawlers, parsers and, increasingly, by other agents. Nobody measures how true it is, or what its errors cost the agents that rely on it.

Tributary builds a world where the truth is known, captures metadata from it the way production systems do, and measures the gap, and the cost of the gap.

## The one-line pitch
"I measured where pipeline metadata lies to AI agents, and what those lies cost."

## What Tributary is
1. **An Estate**: a company built on real public data, running real Airflow 3 pipelines, with a truth manifest that records the correct lineage, PII locations, glossary links and metric definitions.
2. **A capture and storage stack**: OpenLineage ingestion, runtime capture for Python tasks, query-log and SQL lineage, schema crawling, all stored with provenance in an Iceberg metadata lakehouse that supports time travel.
3. **An agent layer**: enrichment agents that write metadata, consumer agents that read it, a governed MCP server between them, and lineage recording of every agent data access.
4. **A simulation harness**: question banks, fault injection, experiment arms and statistics that score everything against truth.
5. **A playground**: a static web app that replays recorded runs.

## Candidate novelty (provisional levels after the M0 prior-art pass; details in PRIOR_ART.md and ADR-009)
No claim is `verified-novel`. Public text must not say "first" for any of them, and must say "to our knowledge, searches through 2026-11-29 found none that ...".
- N1. A lineage and metadata benchmark whose ground truth is known by construction or by audited annotation. **verified-partial**: other lineage benchmarks exist (OmniMart; a 1,700-lineage manually annotated set). Ours differs by scoring captured metadata from real runs against truth verified by perturbation, plus an annotation-agreement protocol.
- N2. Runtime lineage capture for arbitrary Python tasks, scored against truth. **verified-partial**: Python provenance tools exist (Vamsa static, noWorkflow runtime); Airflow's provider calls PythonOperator a black box. Ours: capture inside Airflow tasks, emitted as OpenLineage, scored against truth.
- N3. Agent-initiated data access recorded as lineage, **reframed (N3')**: measured fidelity and attribution accuracy of agent-access lineage against ground truth. Recording it already exists (OpenLineage RFC #4484 and a public reference implementation); the reference implementation says it does not score against ground truth.
- N4. Measured spread of errors when agents read metadata that other agents wrote. **verified-partial**: multi-agent memory-poisoning propagation is studied (Liu et al. 2026). Ours: the shared state is governed data-platform metadata with provenance labels.
- N5. The cost of metadata error expressed as agent answer accuracy (captured vs true context). **verified-partial**: text-to-SQL work tests missing descriptions and schema drift, not wrong lineage or classifications.

## Non-goals
- Not a production data catalog. Not competing with any vendor. Reimplementation exists for learning and measurement.
- Not a general SQL lineage tool for all dialects. Postgres is first-class; other dialects are parsed only for the T1 corpus.
- Not a hosted service. The public demo replays recorded runs as a static site.
- No paid services of any kind.
- No real personal data, ever.

## Success criteria
- M1 alone is publishable: E1 results with confidence intervals on T1/T2 data, plus a working break-the-pipeline view.
- Every headline number reproduces from a clean clone with `make estate run score` (minus model nondeterminism, which is reported).
- Every data asset has a data card and passes `make data-audit`.
- Asmit can explain every gate in LEARNING.md without notes.
- At least one upstream issue or PR (Airflow OpenLineage provider or OpenLineage spec discussion) grounded in Tributary evidence.

## Audience
Data-platform engineers, people building context layers for agents, and agent-evaluation researchers.
