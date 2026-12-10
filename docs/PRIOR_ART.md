# PRIOR_ART.md — M0 checklist

Verification levels: `unverified` → `searched` (no prior work found after a recorded search) → `verified-novel` / `verified-partial` (prior work exists but differs; say how) / `exists` (cut or reframe).

**Status of this pass (2026-11-29):** two rounds of searches done, from titles, abstracts, landing pages and some primary GitHub pages (OpenLineage RFC #4484 read in full; PR #4480 and the BearingNode evidence matrix summarised). No paper has been read in full text (OmniMart is paywalled; others only as abstracts). Every level below is therefore **provisional**. A claim is not final until the "to finish" items for it are done and Asmit has reviewed it.

| Claim | Level (provisional) | Summary |
|---|---|---|
| N1 lineage benchmark with ground truth | verified-partial | Close prior work exists (OmniMart, 206 edges). Tributary differs on how truth is made and what is measured. |
| N2 runtime lineage for Python tasks | verified-partial | Python provenance research exists (noWorkflow, Vamsa). None found that scores OpenLineage-style capture against truth in Airflow. |
| N3 agent access recorded as lineage | exists → reframe (N3′ verified-partial) | OpenLineage RFC #4484 and a reference implementation already record MCP calls as lineage. The lab's own evidence matrix says it does not score fidelity against ground truth, so N3′ ("scored fidelity and attribution accuracy against truth") is open as far as found. |
| N4 error spread among agents | verified-partial | Multi-agent memory-poisoning propagation is already studied (Liu et al. 2026, with CIs and a released benchmark). Found none where the shared state is agent-written data-platform metadata. |
| N5 cost of metadata error in agent accuracy | verified-partial | Text-to-SQL schema/metadata perturbation work exists. Found none that compares captured vs true lineage context. |

Rule: public text may only call something novel at `verified-novel`, and must cite the search record. Nothing here is at `verified-novel`.

## Search records

### N1 — lineage benchmark with ground truth
- Queries run 2026-11-29: "column-level lineage extraction benchmark dataset ground truth evaluation".
- Found:
  - **OmniMart**, "A Transform-Stratified Benchmark for Column-Level Lineage Extraction" (IDEAL 2026, doi 10.1007/978-3-032-45367-9_13). 14 transformation models, 206 labelled column edges, 11 transform types. Compares SQLGlot and sqllineage against two LLMs. Reports per-edge P/R/F1 with Wilson intervals. Public release claimed. Source: https://www.springerprofessional.de/en/a-transform-stratified-benchmark-for-column-level-lineage-extrac/54000394 (abstract only; full text is paywalled).
  - **Schema Lineage Extraction at Scale** (arXiv 2508.07179, Yin, Chen, Lee, Liu; 2025-08-10): multilingual enterprise pipeline lineage extraction with the SLiCE composite metric and a benchmark of **1,700 manually annotated lineages from real industrial scripts**; 12 language models from 1.3B to 32B evaluated. Ground truth is manual annotation (closest to Tributary's T1). The abstract page does not say whether the data is released or under what license. Granularity is schema/table/transformation components rather than OpenLineage column edges.
  - OmniMart's data release: the abstract claims a public release, but searches found no repository or download location. Not confirmed.
  - **LineageX** (ICDE 2025): column lineage extraction system for SQL.
- How Tributary differs (to be confirmed against full texts):
  - Truth is verified by perturbation testing (DQ8) on real running pipelines, not only hand-labelled SQL.
  - Evaluation covers capture through real Airflow runs and OpenLineage events, not only static SQL parsing.
  - Real-code corpus with an annotation-agreement protocol (T1).
  - Scores downstream agent accuracy, not only edge F1.
- Consequence: **do not call N1 "the first lineage benchmark".** Position it as a benchmark for captured metadata, scored end to end.
- To finish: obtain OmniMart's full text or released data. Check whether its labels are human-annotated or constructed. Search for other lineage benchmarks (dbt, DataHub, Spark, OpenLineage test suites).

### N2 — runtime lineage for arbitrary Python tasks
- Queries run: "runtime lineage capture Python pandas dataframe OpenLineage fine-grained provenance"; "noWorkflow OR Vamsa provenance capture Python scripts".
- Found:
  - **noWorkflow** (Pimentel et al.; 2026 retrospective in Information Systems): transparent fine- and coarse-grained provenance capture from Python scripts.
  - **Vamsa** (KDD 2020, arXiv 2001.01861): provenance extraction from Python data-science scripts, evaluated for accuracy on a set of scripts.
  - **mlinspect**: inspection of ML preprocessing pipelines.
  - **DSLog** (SIGMOD workshop 2025): cell-level provenance capture in NumPy.
  - OpenLineage pandas examples exist as blog posts. They emit events by hand (e.g. the Deloitte blog), not automatic capture.
- Airflow's own provider: `PythonExtractor` exists. See the Airflow section below for what it does.
- How Tributary may differ: capture for arbitrary Airflow Python tasks emitted as OpenLineage and scored against a verified truth manifest. Unconfirmed.
- To finish: read Vamsa's evaluation setup. Check what PythonExtractor actually extracts. Search OpenLineage issues for automatic Python/pandas capture.

### N3 — agent-initiated data access recorded as lineage
- Queries run: "OpenLineage agent MCP actor-initiated data access issue AgentRunFacet"; a GitHub-scoped follow-up.
- Found:
  - **OpenLineage RFC #4484** (opened 2026-04-23): "Lineage for runtime actor-initiated data interactions — MCP calls, API requests, and agentic read/write operations". https://github.com/OpenLineage/OpenLineage/issues/4484. Still open. Maintainers engaged. Cross-referenced in modelcontextprotocol/modelcontextprotocol#2638.
  - **PR #4480**: proposed an agent identifier and a signed policy attestation. Maintainers were unsure it belonged in the core spec. Moved to a community facet (per #4484 discussion).
  - **BearingNode lab** (https://github.com/BearingNode/bearingnode-lab), a reference implementation: an instrumented `postgres-mcp` server emits an OpenLineage `RunEvent` per SQL statement to Marquez, with `traceId`/`spanId`. Has 112 unit tests, 20 integration tests and an evidence matrix of 11 requirements (2 met, 9 partly met). Its comment on #4484 describes it as AI-assisted.
- Consequence: recording agent access as OpenLineage events **already exists**. N3 as written is `exists`. It must be reframed.
- **PR #4480** (AgentAttributionRunFacet, by aeoess): closed. Proposed fields included an agent identifier and an attestation of the governance policy in force (names seen: `agentId`, `accessedAt`, `covenantInEffect`, digest fields). Maintainer comments: kacpermuda (2026-04-22) said the property seems to belong at dataset level, not run level; jakub-moravec (2026-04-28) said it was too tailored to one implementation and should be decoupled; mobuchowski (2026-05-07) was unsure it is in OpenLineage's scope and suggested a custom/community facet. (From a summary of the PR page, not a line-by-line read.)
- **RFC #4484 follow-up** (comment 2026-10-07 by the RFC author): the lab's remaining asks are a caller reference for ad hoc, undeclared access, a run-to-trace link (`traceId`/`spanId`), and no authority claim; the author notes that in LineageFacet 1-0-0 (PR #4804) `type` is a closed enum, so an earlier ask was withdrawn.
- **BearingNode evidence matrix** (2026-10-06): 11 requirements, 2 met, 9 partly met. Its own text says it does not score lineage fidelity against any ground truth; it checks events are emitted.
- Candidate reframe N3′ (Asmit decides; proposed in ADR-009): "measured fidelity and attribution accuracy of agent-access lineage against ground truth". Nothing found so far scores this. It is narrower than the original N3. Tributary's C8 design (every MCP call emits a run event with an OpenTelemetry span link) overlaps with the RFC; present Tributary as a measurement of it, not an invention of it.
- Also note: #4484 is the upstream issue/PR target named in PROJECT.md's success criteria. Tributary evidence could feed it (see ROADMAP M6).
- To finish: read #4480 and the lab's evidence matrix. Check the MCP-side issue. Search for vendor docs (Atlan, DataHub, Collibra) on agent-access lineage.

### N4 — error spread when agents read metadata other agents wrote
- Query run: "multi-agent shared memory poisoning error propagation between LLM agents study".
- Found (all about agent memory or shared state, not data-platform metadata):
  - "Memory Poisoning Propagation and Repair Mechanism in Multi-Agent Collaborative Environments" (ACM 2026).
  - "From Untrusted Input to Trusted Memory: A Systematic Study of Memory Poisoning Attacks in LLM Agents" (arXiv 2606.04329; ICML 2026 listing).
  - "Error Propagation and Memory Contamination in Tool-Using LLM Agents" (Helsinki thesis, June 2026): 880 trajectory pairs, shows contamination without an adversary.
  - "When Successful Collaboration Becomes an Attack Surface: Insider Memory Poisoning in Multi-Agent Systems" (arXiv).
- How Tributary differs: the shared medium is a governed metadata catalog with provenance labels, and truth is known. Not confirmed by full reads.
- To finish: read the Helsinki thesis (closest on "no adversary"). Search for catalog or knowledge-graph poisoning specifically.

### N5 — cost of metadata error in agent answer accuracy
- Query run: "text-to-SQL robustness noisy schema metadata perturbation benchmark column descriptions".
- Found:
  - **Dr.Spider** (diagnostic robustness benchmark; awslabs/diagnostic-robustness-text-to-sql, 17 perturbation sets).
  - **EvoSchema** (VLDB 2025): controlled schema perturbations for text-to-SQL robustness.
  - **Synthetic SQL Column Descriptions and Their Impact on Text-to-SQL Performance** (arXiv 2408.04691): effect of column descriptions on BIRD.
  - Table perturbation work (ACL 2022) and enterprise text-to-SQL benchmarks.
- How Tributary differs: perturbs lineage, classification and glossary context (not just schema), and compares captured against true context for question types like impact and root cause. Unconfirmed.
- To finish: check whether any work evaluates lineage-aware agents. Check the EvoSchema and Dr.Spider perturbation taxonomies against the planned faults.

## Also recorded in M0

### Marquez (what it already does, so the receiver doesn't overclaim)
- Reference implementation of OpenLineage: a metadata server that collects OpenLineage events and exposes a lineage API. Sources: https://marquezproject.ai/, https://marquezproject.ai/blog/column-lineage-demo/.
- Supports column-level lineage via its API.
- Facts from GitHub (2026-11-29): Apache-2.0; Java; active (last push 2026-11-23); **latest release found is 0.50.0 (2024-10-24)**, so releases have slowed while the repo stays active.
- Release notes show it keeps dataset versions (0.49.0 added "Dataset schema versions"), job-to-job lineage, job tagging, a data-quality view and column-lineage queries. So "versioned history of datasets" is not a Tributary novelty. What Marquez release notes do not mention (not verified as absent): provenance labels per fact, bitemporal valid_from/valid_to, scoring against truth. Say "not found in the release notes" rather than "Marquez lacks it".
- Still unchecked: its storage model details and whether any API supports "as of" lineage queries.

### Airflow OpenLineage provider
- Docs checked: `apache-airflow-providers-openlineage` stable = **2.21.1**. It requires `apache-airflow>=2.11.0` and `openlineage-python>=1.55.0`. Sources: provider index page and PyPI listing. Which Airflow 3.x release to pair with it is not decided.
- **Extraction precedence** (provider docs, "Implementing OpenLineage in Operators"):
  1. A custom `Extractor` registered for the operator class name.
  2. OpenLineage methods on the operator (`get_openlineage_facets_on_start/complete/failure`).
  3. Hook-level lineage. Used when extractor and methods return no inputs and outputs; merged with other metadata.
  4. Inlets and outlets. Last resort, limited support. Airflow Assets in inlets/outlets always appear in the `airflow` run facet.
  5. If none apply, events still emit but inputs and outputs are empty.
- Fallback rules between methods: no `on_failure` → `on_complete`; no `on_complete` → `on_start`.
- Extractors known from the docs: `BashExtractor`, `PythonExtractor` (source files linked from the guide).
- **"Supported classes" page, read 2026-11-29** (provider 2.21.1 docs; about 129 class names). Key statements:
  - PythonOperator is named as a "black box capable of running arbitrary code, which usually prevents the extraction of input/output datasets". The remedy offered is **hook-level lineage**: if a supported hook method runs inside the callable, lineage can be captured from it; for SQL hooks (mostly `DbApiHook` subclasses) it can also record the SQL text and query IDs, with a pair of child OpenLineage events per query.
  - "The level of detail captured varies between hooks and methods."
  - SQL operators deriving from `BaseSQLOperator` may be supported out of the box, only when they use a supported hook and a similar attribute convention (e.g. query stored in `self.sql`). The doc itself warns that, because the page is auto-generated, some listed operators may not carry full lineage.
  - Supported SQL databases listed include AthenaSQL, AwsDuckDB, BigQuery, Databricks, Jdbc, MsSql and more; the list continues on the page and Postgres appears among the hooks.
- Consequence for Tributary: a Python task that reads and writes with pandas (not through a supported hook) is exactly the documented black-box case. That is the gap N2 targets, and it supports the Estate having `python-black-box` tasks (ADR-006). The provider also confirms what we can score: hook-level lineage is a second capture path that must be reported separately from runtime capture.
- Pin: apache-airflow 3.4.0 with provider 2.21.0, see ADR-002.

### Existing tools that emit OpenLineage for Airflow AI/agent tasks
- Airflow now has a **Common AI Provider** (blog says 6 operators) with `@task.llm`, `@task.agent`, `LLMOperator` and `AgentOperator`; options include human-in-the-loop approval, a `SQLToolset` giving agents database access, and `durable=True` for resuming multi-step agent runs (https://airflow.apache.org/blog/common-ai-provider/). Whether these operators implement OpenLineage methods is **still not confirmed**: a search for it returned only the general OpenLineage guides, and the class names do not appear in the provider's "Supported classes" page (checked for `LLMOperator` and `AgentOperator`: absent). Absence from that page is weak evidence of no extractor, not proof. Check the provider source before relying on either answer. This matters for N2/N3 and for the Estate's `llm-task`.
- Worth noting for N3: `SQLToolset` lets an Airflow agent query a database, which is an agent data-access path that would be lineage-relevant.
- No third-party tool found yet that emits OpenLineage for them. The Atlan result found was a general "Airflow OpenLineage for AI" article, not evidence of agent-task emission.

### Text-to-SQL benchmarks that perturb schemas or metadata
- Dr.Spider, EvoSchema, ACL 2022 table perturbation, BIRD column-description study. See N5.
- Also noted: "Pervasive Annotation Errors Break Text-to-SQL Benchmarks and Leaderboards" (VLDB; reports 52.8% annotation errors in BIRD Mini-Dev and 62.8% in Spider 2.0-Snow). This is relevant to why Tributary's checkers compute answers from truth, and to the Spider/BIRD "style only" decision.

## Empirical observations from our own smoke run (2026-11-29)
Exploratory only: one tiny Dag, one run, Airflow 3.4.0 with provider 2.21.0 in the official Docker image, Postgres 16.16, file transport. **Not a measurement and not usable in any claim** (no data audit, n=1). Events and Dag are saved in `docs/notebook/evidence/` (`m0_airflow_smoke_openlineage_events.jsonl`, `m0_airflow_smoke_dag.py`). What the 20 captured events showed:
- **Multi-statement SQL operator (`SQLExecuteQueryOperator`, Postgres):** reported input `smoke_src` and outputs `smoke_sql_out` and `smoke_src`, with column lineage. The output `smoke_src` carried a column lineage facet for a column `name_u` that does not exist in that dataset's own schema (`id`, `name`): the lineage of the CREATE TABLE AS statement was attached to a second output. That is a concrete example of captured metadata that contradicts itself.
- **Column-lineage transformation types were empty** (`transformations: []`, `transformationType: ""`) even for `upper(name)`. So transformation-type scoring cannot assume the provider supplies types, at least for this operator and version. To check on more statements.
- **PythonOperator using raw psycopg2:** START and COMPLETE with **no inputs and no outputs**, although it read one table and wrote another. This matches the documented "black box" and is exactly the case runtime capture (N2) targets.
- **PythonOperator using PostgresHook:** hook-level lineage produced child events (`...python_hook.hll_query.N`) per query: the SELECT reported the input table; DROP and CREATE reported the output table; the two parameterized `INSERT ... VALUES (%s,%s)` calls reported **no** output.
- **BashOperator:** no datasets (expected).
- The run facet keys included `airflowDagRun`, `processing_engine` and `tags`; job facets included `jobType`, `ownership` and `sql`.
Use: these confirm the coverage hypotheses in `estate/spec/pipelines.yaml` and give early fault ideas for E1; they do not replace the planned experiment.

## Common AI Provider source check (2026-11-29)
Read `providers/common/ai/src/airflow/providers/common/ai/operators/agent.py` (about 127 KB) and `llm.py` (about 34 KB) at repository HEAD. Searching both for "openlineage", "get_openlineage_facets" and "lineage" found **no OpenLineage code**. They import an `observability` module (run-identity attributes and span stamping, which looks like tracing, not lineage). So at HEAD these operators do not implement OpenLineage methods and have no entry in the provider's supported classes. Caveat: HEAD is newer than the pinned 3.4.0 provider versions, and the OpenLineage provider could in principle carry an extractor for them; neither the supported-classes page nor this search shows one. Consequence: an LLM or agent task built with these operators is invisible to lineage unless we add an extractor, which supports the N3 reframe (scored agent-access lineage) and the Estate's `llm-task` tag.

## Second-pass reads (2026-11-29)
How these were read: each page or PDF was fetched and queried for specific facts (the tool returns an extract, not the whole paper). Treat numbers as read from the paper but not re-checked against tables. OmniMart (Springer, paywalled) was not read beyond its abstract.

| Paper | What it actually is | Effect on our claim |
|---|---|---|
| Yin et al., arXiv 2508.07179 (Aug 2025) | Benchmark of 1,700 manually annotated lineages from 50 real enterprise scripts (SQL, Python/PySpark, C#); unit is a structured mapping with source_schema, source_table, transformation, aggregation (not clearly column edges). Static scripts only. No annotator count or agreement statistic found. Release and license not stated on the page. Limitation they state: no access to enterprise context | **N1 stays verified-partial.** It is real-code, human-annotated, static. It does not test captured runtime metadata, truth by perturbation, or agent consumers. Our T1 annotation protocol (agreement thresholds) goes beyond what they report. |
| Vamsa, arXiv 2001.01861 (KDD 2020) | Provenance from Python data-science scripts by **static analysis** with an API knowledge base; evaluated on 26K scripts (1.2K Kaggle, 24.8K notebooks) with ground truth manually extracted for 150 scripts per set; precision/recall roughly 90 to 100% depending on task. No OpenLineage or Airflow mention | **N2 stays verified-partial, but wording changes.** Vamsa is static; noWorkflow is runtime Python provenance (see below). Neither emits OpenLineage from Airflow tasks or scores against a truth manifest. Say "runtime capture inside Airflow tasks, emitted as OpenLineage and scored against verified truth", never "first runtime Python provenance". noWorkflow (Pimentel et al., Information Systems 2026 retrospective) was read from the publisher page: it is a **runtime** tracer (AST rewriting plus import and audit hooks) with fine- and coarse-grained provenance, exported as Versioned-PROV and Prolog; evaluated with questions adapted from the First Provenance Challenge; no Airflow or OpenLineage emission stated; scalability limits on scripts with very many function calls. So prior art includes runtime Python provenance, not only static analysis. |
| Liu et al., "Memory Poisoning Propagation and Repair in Multi-Agent Collaborative Environments" (ACM 2026) | 4 to 8 agents with shared or broadcast memory; 12,000 poisoned samples over 60 scenarios and 6 domains (path planning, resource contention, knowledge coordination); structured memory records; metric is cross-agent propagation path coverage (reduced 78.1% by their repair); bootstrap 95% CIs; benchmark released as a surrogate. Not catalog or lineage metadata | **N4 stays verified-partial, and this is the closest paper.** Multi-agent propagation of poisoned shared memory is already studied with a similar design. What is not found: shared state that is data-platform metadata with provenance labels, and effects on downstream data questions. |
| Shaikh, Helsinki thesis (June 2026) | **Single agent** with persistent FAISS memory; 880 trajectory pairs; contamination from the agent's own errors persists across episodes (reuse rate 0.589; error 3.95 times the no-memory baseline in one setup); confidence-gated writes cut false memories 52.8%. One frontier model, programmatic tasks | My earlier note called it close to N4; correction: it is single-agent, so it supports "contamination without an adversary" but not multi-agent spread. |
| "From Untrusted Input to Trusted Memory" arXiv 2606.04329 | Single agent; four memory write channels; nine structural vulnerabilities; metrics ASR and RSR; no confidence intervals or release stated | Adjacent only. |
| Synthetic SQL Column Descriptions, arXiv 2408.04691 | Tests gold, synthetic and **missing** column descriptions on BIRD with six models; gains are small (for example GPT-4o 0.3013 with no descriptions vs 0.3328 gold); does not test wrong metadata; no lineage; data promised "will be made available" | **N5 stays verified-partial.** The gap we address is *wrong* or *stale* lineage and classifications, not missing descriptions. |
| EvoSchema, VLDB 2025 | Column and table perturbations (add, remove, rename, split, merge) on BIRD; perturbation applies to the schema DDL; execution accuracy drops, for example Code Llama about 58% to 38 to 41% on some table/column changes; benchmark released on GitHub | Adjacent: schema drift, not lineage or governance metadata. A source of fault types for the harness (renames, splits, merges), which also appear in DATA.md §3.4. |
| Dr.Spider, arXiv 2301.08881 (ICLR 2023), read 2026-11-30 from the arXiv HTML | 17 perturbations over the database (schema-synonym, schema-abbreviation, DB-content-equivalence), the question (nine kinds of phrasing changes) and the SQL (five kinds of value or operator changes). Best model drops 14.0% overall and 50.7% on the hardest perturbation. No perturbation involves wrong or stale metadata, descriptions or lineage | **N5 stays verified-partial.** Its database perturbations rename or swap columns, which is schema drift, not wrong lineage or wrong classifications. Useful fault ideas for the harness: synonym, abbreviation, content-equivalent column swap |

Net effect: no claim moved to `verified-novel`. N4's relative novelty weakened (Liu et al.); N3′ and N5 remain the most open. All wording must stay at "to our knowledge, searches through 2026-11-29 found none that ...".

## Open items before M0 can close
1. Full text of OmniMart: still unread (only Springer's paywalled page exists; a second search on 2026-11-30 found no free copy or data release). Dr.Spider: read.
2. Common AI Provider: checked at HEAD (no OpenLineage code); recheck against the pinned version if it is ever used.
3. Marquez storage model and any "as of" query support (release notes only so far).
4. Asmit decides N3's reframe and which claims to cut or keep in PROJECT.md (proposed in ADR-009).
