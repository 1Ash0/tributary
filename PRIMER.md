# PRIMER.md — every concept gate for Tributary

This primer is for learning, not for building. Each section (G01–G32) is self-contained: you can paste one section into any chat model and learn from it. Claude Code will send you here by gate ID when you need a concept.

## How to use a section with a chat model
Paste the section, then this prompt:

> I am building Tributary, a project that measures how accurate data-pipeline metadata (lineage, classifications, glossary) is and what its errors cost AI agents. Teach me this gate. Start from first principles, assume I know Python, SQL basics and data structures. Explain each core idea with a small concrete example, then quiz me with the self-check questions one at a time. Don't move on until my answer is correct and complete. Correct me precisely when I'm wrong.

A gate is passed when you can answer every self-check question without notes. Then mark it in `docs/LEARNING.md`.

## Project context (paste with any section if the model needs it)
Tributary runs a company built on real public e-commerce data through real Apache Airflow 3 pipelines and dbt models. It knows the true lineage (which columns feed which), true PII locations and true glossary links. It captures metadata the way production systems do (OpenLineage events, SQL parsing, query logs, runtime hooks, schema crawling), stores it in an Apache Iceberg metadata lakehouse with provenance and time travel, lets AI agents enrich and read it through an MCP server with access policies, and scores everything against truth with careful statistics.

---

## Milestone M0

### G01 Data platforms & orchestration
**Why it matters here:** the Estate is a small data platform. You need the vocabulary to reason about it.
**Core ideas**
- A data platform moves data from sources (apps, files, APIs) into storage (warehouse/lake), transforms it into useful tables, and serves it to consumers (dashboards, analysts, ML, agents).
- ETL vs ELT: transform before loading vs load raw first and transform inside the warehouse. Modern stacks mostly do ELT (dbt runs transformations in the warehouse).
- Batch vs streaming: process data in scheduled chunks vs continuously. Tributary is batch.
- An orchestrator decides *what runs when, in what order, and what happens on failure*. It does not usually move data itself; it triggers the things that do.
- A DAG (directed acyclic graph) expresses task order: edges are "must finish before". Acyclic means no loops, so there is always a valid order (topological sort).
- Idempotency: running a task twice for the same input interval gives the same result. This makes retries and backfills safe. Usual technique: write to a partition keyed by the interval, overwrite it, never append blindly.
- Backfill: running a pipeline for past intervals. Only safe if tasks are idempotent and parameterised by interval, not by "now".
- Data intervals: a scheduled run processes a time window (e.g. yesterday). The run's logical date identifies the window, not the wall-clock time it ran.
**Worked example:** a daily Dag: `extract_orders(interval) → load_raw → dbt_staging → dbt_marts → refresh_dashboard`. If `dbt_marts` fails at 3am and you rerun it at 9am for the same interval, idempotency guarantees the same output.
**Pitfalls:** using `datetime.now()` inside tasks (breaks backfills); appending instead of overwriting partitions (duplicates on retry); confusing orchestration with transformation.
**Self-check**
1. Why must DAGs be acyclic, and what algorithm gives a valid execution order?
2. Define idempotency and give one technique that makes a load task idempotent.
3. What is a data interval, and why should a task use it instead of the current time?
4. ELT vs ETL: which one does a dbt-based stack use, and why?
**Go deeper:** Airflow docs "Core Concepts"; DDIA ch.10 (batch processing).

### G05 Lineage fundamentals
**Why it matters here:** lineage is the main object Tributary measures.
**Core ideas**
- Lineage = the graph of how data flows: which datasets (and columns) were used to produce which others, by which jobs, in which runs.
- Three entity types (the OpenLineage model): **Job** (a definition, e.g. a Dag task), **Run** (one execution of a job), **Dataset** (a table/file read or written).
- Table-level lineage: table A → table B. Column-level lineage: A.price → B.revenue. Column level is far harder and far more useful (impact analysis, PII tracking).
- Direct vs indirect dependency: a column is *directly* derived when its value is computed from the source column (`revenue = price * qty`). *Indirect* when the source only influences which rows appear or how they group (a `WHERE status = 'paid'` filter, a `GROUP BY`, a join key).
- Static lineage (from code: parse SQL or Python without running it) vs runtime lineage (observe what a running job actually read and wrote). Static sees intent; runtime sees reality but only for the paths that executed.
- Push vs pull capture: systems emit lineage events as they run (push, e.g. OpenLineage) vs a crawler reads logs/catalogs later (pull, e.g. query-history parsing).
- Error types: **false edges** (over-approximation: claiming B depends on A when it doesn't) and **missing edges** (under-approximation). Over-approximation often comes from linking every input to every output of a job ("cartesian" lineage).
- Uses: impact analysis (what breaks downstream if I change X), root-cause analysis (what upstream caused this bad value), compliance (where does PII flow), trust (is this table built from certified sources).
**Worked example:** a job reads `orders` and `customers`, writes `daily_revenue(day, revenue)`. Cartesian lineage says both tables feed both columns. Truth: `revenue` depends directly on `orders.price, orders.qty`; indirectly on `orders.status` (filter); `customers` contributes nothing if it's only joined but no column used — and that join can still be an indirect dependency if it filters rows.
**Pitfalls:** treating table-level lineage as good enough for PII; ignoring indirect edges; assuming static lineage reflects what ran.
**Self-check**
1. Name OpenLineage's three core entity types and how they relate.
2. Give one example each of a direct and an indirect column dependency.
3. Why does cartesian (all-inputs-to-all-outputs) lineage create false edges? Give an example.
4. Static vs runtime lineage: one strength and one weakness of each.
5. Which lineage error is more dangerous for PII compliance, and why?
**Go deeper:** OpenLineage docs "Object Model"; sqllineage docs "Column-Level Lineage design".

---

## Milestone M1

### G02 Airflow 3 architecture
**Why it matters here:** you run, debug and instrument Airflow; you must know which component does what.
**Core ideas**
- **Scheduler:** decides which task instances should run, based on schedules, dependencies and state; hands them to an executor.
- **Executor:** how tasks get run: LocalExecutor (subprocesses), CeleryExecutor (a worker pool via a queue), KubernetesExecutor (a pod per task), Edge executors for remote workers.
- **Workers:** run task code. In Airflow 3, workers run tasks through the **Task SDK** and talk to the **API server** via the **Execution API**; they do not access the metadata database directly. Each task gets a short-lived token scoped to its task instance.
- **API server:** serves the UI and REST API and the Execution API.
- **Dag processor:** parses Dag files into serialized Dags stored in the metadata DB; a separate component in Airflow 3.
- **Triggerer:** runs asynchronous triggers for deferrable operators (tasks that wait without holding a worker slot).
- **Metadata database:** stores Dag runs, task instances, state, XComs, connections, serialized Dags.
- Task instance states: scheduled, queued, running, success, failed, up_for_retry, skipped, deferred, etc.
- Dag bundles and versioning: Airflow 3 can track which version of a Dag ran.
**Worked example:** you trigger a Dag; the scheduler creates a Dag run and schedules its first task; the executor queues it; a worker picks it up, runs it via the Task SDK, reports state through the Execution API; the scheduler sees success and schedules the next task.
**Pitfalls:** putting heavy work at Dag-file top level (runs at every parse); assuming workers can query the metadata DB (not in Airflow 3); confusing Dag parse time with run time.
**Self-check**
1. What does the scheduler do, and what does it delegate to the executor?
2. Why does Airflow 3 forbid workers from touching the metadata DB directly? What do they use instead?
3. What problem do deferrable operators and the triggerer solve?
4. Why is top-level code in a Dag file dangerous?
**Go deeper:** Airflow docs "Architecture Overview", "Task SDK", "Deferrable Operators".

### G03 Airflow authoring
**Why it matters here:** the Estate's pipelines must use the features real teams use.
**Core ideas**
- **Operators** are task templates (SQL, Bash, Python, provider operators). **TaskFlow** (`@task`) turns Python functions into tasks and passes return values via XCom automatically.
- **XCom:** small values passed between tasks via the metadata store (or a custom backend). Not for large data; pass references (table names, paths).
- **Connections and hooks:** connections store credentials and endpoints; hooks are the client code that uses them. Lineage can be extracted at hook level.
- **Dynamic task mapping:** `task.expand(x=[...])` creates N parallel task instances at run time from a list.
- **Assets** (Airflow 3; formerly Datasets): declare that a task produces an asset; another Dag can be scheduled on that asset being updated (data-aware scheduling). Assets express intended dependencies, which you'll compare with observed lineage.
- **Human-in-the-loop** operators: pause a run for a human decision.
- **Common AI provider:** `@task.llm`, `AgentOperator` for LLM and agent tasks; Tributary uses these with local models.
- Retries, retry delay, timeouts, trigger rules (`all_success`, `one_failed`, etc.).
**Worked example:**
```python
@task
def list_sellers(): return ["s1","s2","s3"]
@task
def build_seller_report(seller_id): ...
build_seller_report.expand(seller_id=list_sellers())
```
Three mapped task instances run; each should emit its own lineage.
**Pitfalls:** passing DataFrames through XCom; non-idempotent mapped tasks; forgetting that mapped tasks' lineage can be collapsed or duplicated by tools.
**Self-check**
1. What is XCom for, and what should never go through it?
2. Write (in words) how dynamic task mapping creates tasks at run time.
3. How do Assets differ from lineage? Why might they disagree?
4. What's the difference between a connection and a hook?
**Go deeper:** Airflow docs "TaskFlow", "Dynamic Task Mapping", "Assets", "Human-in-the-loop".

### G04 Data modelling & dbt
**Why it matters here:** most real lineage lives in dbt-style SQL; the Estate and T1 corpus are dbt.
**Core ideas**
- Layering: **raw/source** (as loaded) → **staging** (cleaned, renamed, typed, one model per source table) → **intermediate** → **marts** (business-facing facts and dimensions).
- Dimensional modelling: **fact tables** (events/measurements: order_items, payments) and **dimension tables** (descriptive: customers, products). Grain = what one row represents; always state it.
- dbt: models are SELECT statements in files; `{{ ref('model') }}` creates dependencies between models; `{{ source('raw','orders') }}` points to raw tables; dbt builds a DAG from refs and runs models in order.
- Materializations: view, table, incremental (process only new rows), ephemeral (inlined CTE).
- dbt compiles Jinja+SQL to plain SQL (`target/compiled`); the **manifest.json** contains the model graph — a source of declared lineage.
- dbt tests: `unique`, `not_null`, `relationships`, `accepted_values`, custom tests.
**Worked example:** `stg_orders` cleans raw orders; `fct_orders` joins `stg_orders` with `stg_payments` at order grain; `mart_daily_revenue` aggregates to day grain. Lineage of `mart_daily_revenue.revenue` goes through `fct_orders.amount` back to `raw.payments.payment_value`.
**Pitfalls:** mixing grains in one table (double counting); assuming dbt's model-level graph equals column lineage (it's table level).
**Self-check**
1. Define grain and explain how a grain mismatch causes double counting.
2. What does `ref()` do beyond inserting a table name?
3. Why is the dbt manifest declared lineage, and at what granularity?
4. When would you use an incremental model, and what's its idempotency risk?
**Go deeper:** dbt docs "Best practice guides: How we structure our dbt projects"; Kimball, *The Data Warehouse Toolkit* (ch.1–2).

### G06 OpenLineage spec
**Why it matters here:** OpenLineage events are the main captured signal and the receiver's input.
**Core ideas**
- A **RunEvent** has: `eventType` (START, RUNNING, COMPLETE, ABORT, FAIL, OTHER), `eventTime`, `run` (with `runId`, a UUID), `job` (`namespace`, `name`), `inputs` and `outputs` (datasets with `namespace` and `name`), `producer` (URI of the emitting code), `schemaURL`.
- **Facets:** typed extension objects attached to run, job, or dataset (and input/output-specific facets). Examples: schema facet (columns), dataSource, SQL facet (the query), columnLineage facet (output column → input fields with transformation info), error message facet, parent run facet (links a task run to its Dag run).
- **Naming:** dataset namespace identifies the system instance (e.g. `postgres://host:5432`); name identifies the object (e.g. `db.schema.table`). Consistent naming is what lets events from different producers join.
- Lifecycle: a run typically emits START then COMPLETE or FAIL; consumers must merge information across events of the same runId; events can arrive late or twice.
- Airflow integration: the OpenLineage provider emits events per task. It resolves lineage in order: user-registered custom extractors, then OpenLineage methods on the operator, then hook-level lineage when the operator provides no datasets. Python/Bash operators report source code but don't infer datasets from arbitrary code.
- Spec evolution: experimental proposals exist for explicit lineage facets, and open discussions on how to represent agent-initiated access.
**Worked example:** a SQL task writes `public.daily_revenue` from `public.orders`: START event with job name `etl.daily_revenue.build`, inputs `[orders]`; COMPLETE event adds output `daily_revenue` with a schema facet and a columnLineage facet mapping `revenue ← orders.price, orders.qty`.
**Pitfalls:** treating each event as complete truth (merge per runId); inconsistent dataset names across producers; dropping unknown facets.
**Self-check**
1. List the required parts of a RunEvent.
2. What is a facet, and what are the three things facets can attach to?
3. Why does dataset naming consistency matter for building a graph?
4. In what order does the Airflow provider look for lineage, and what happens for a PythonOperator?
5. Why must a consumer handle duplicate and out-of-order events?
**Go deeper:** OpenLineage spec and JSON schemas; Airflow OpenLineage provider docs "Developer guide".

### G07 Ingestion engineering
**Why it matters here:** the receiver must never lose or double-count events.
**Core ideas**
- Delivery guarantees: at-most-once (may lose), at-least-once (may duplicate), exactly-once (hard; usually emulated as at-least-once + idempotent processing).
- **Idempotency key:** a deterministic key per logical event so duplicates are detected (e.g. hash of runId+eventType+eventTime+producer, or the raw payload hash).
- **Schema validation** at the edge: validate JSON against the spec's JSON Schema; accept-and-flag vs reject; never silently coerce.
- **Lossless raw storage:** store the payload byte-exact before parsing; derived tables reference it. Lets you re-parse after bugs.
- **Out-of-order handling:** sort/merge by eventTime within a runId; don't assume START arrives first.
- Backpressure and batching; HTTP status semantics (2xx accepted, 4xx client error, 5xx retry).
- Observability of ingestion itself: counts in/accepted/rejected/duplicate, latency.
**Worked example:** the same COMPLETE event arrives twice due to a client retry; the second has the same idempotency key; receiver returns 200 but records `duplicate=true` and doesn't create new facts.
**Pitfalls:** using receive time as event time; parsing before persisting raw; dedup by full payload when producers add volatile fields.
**Self-check**
1. Why is "exactly-once" usually built from at-least-once plus idempotency?
2. Design an idempotency key for OpenLineage events and defend each field.
3. Why store raw before parsing?
4. How should the receiver respond to an unknown facet?
**Go deeper:** DDIA ch.11 (stream processing, idempotence); JSON Schema docs.

### G08 Python runtime instrumentation
**Why it matters here:** runtime capture fills the Python-task lineage blind spot.
**Core ideas**
- **Monkeypatching / wrapping:** replace a library function (e.g. `pandas.read_csv`, `DataFrame.to_sql`, DuckDB `execute`) with a wrapper that records arguments then calls the original. Use `functools.wraps`; restore originals after.
- **Scoping:** only record inside a task; use `contextvars` to know which task/run is active (safe with threads/async).
- **What to record:** dataset identity (path, table, connection), operation (read/write), row counts, schema; not data values.
- `sys.audit` hooks (PEP 578) can observe some low-level events (like `open`) but are coarse; wrappers at library level give semantic names.
- **Limits:** you see what executed, not what could execute; dynamic paths; reads that never happen in this run; libraries you didn't wrap. Column-level detail is hard at runtime (you see DataFrames, not expressions).
- **Overhead:** measure it (time and memory); instrumentation must not change behaviour.
**Worked example:** a PythonOperator calls `pd.read_sql("select * from orders", conn)` then `df.to_sql("seller_kpis", conn)`. Wrappers record `read: orders` and `write: seller_kpis` under the current runId and emit an OpenLineage event with a `capture: runtime` facet.
**Pitfalls:** wrappers that swallow exceptions; global patches leaking across tasks; recording file paths that are temporary.
**Self-check**
1. How does a wrapper preserve the original function's behaviour and signature metadata?
2. Why use `contextvars` instead of a global variable for the current run?
3. Name three things runtime capture can't see.
4. How will you prove the instrumentation didn't change task outputs?
**Go deeper:** Python docs `functools.wraps`, `contextvars`, PEP 578.

### G09 Data quality engineering
**Why it matters here:** the project lives or dies on data quality.
**Core ideas**
- **Data cards:** documented provenance, license, schema, stats, biases, allowed uses for every dataset.
- **Constraint tests:** types, not-null, uniqueness, referential integrity, accepted values, ranges.
- **Distribution checks:** row counts, null rates, value ranges, drift between builds.
- **Determinism:** same seed + inputs → same output hash; pin versions.
- **Truth verification by perturbation (dependency testing):** to check whether output column Y depends on input column X, change X's values (or insert sentinel rows) and re-run; if Y changes, there's a dependency. Sentinel values that survive passthrough confirm direct edges; changes in aggregates confirm aggregation edges; changes only in row sets confirm filter/join (indirect) edges. Limits: a change might not alter outputs if it doesn't affect selected rows; choose perturbations that do.
- **Leakage:** evaluation truth must be unreachable from the system under test.
- **Tiers:** label how much each dataset can be trusted (T1–T4 in DATA.md).
**Worked example:** to verify `mart_daily_revenue.revenue ← payments.payment_value`, multiply payment_value by 2 for one day, rebuild, observe revenue doubles for that day only.
**Pitfalls:** tests that only check schema; perturbations that hit no selected rows (false "no dependency"); generating truth and verifying it with the same code (circular).
**Self-check**
1. What does a data card contain and why is the license clause quoted?
2. Explain perturbation testing and one way it can produce a false negative.
3. How do you distinguish a direct from an indirect dependency with perturbation?
4. What is leakage in this project, and how is it prevented and tested?
**Go deeper:** "Datasheets for Datasets" (Gebru et al.); Great Expectations or pandera docs; literature on data provenance and "why-provenance".

### G10 Annotation & agreement
**Why it matters here:** T1 truth is human-labelled; its quality must be measured.
**Core ideas**
- Write guidelines before labelling; include edge cases and worked rulings.
- **Inter-annotator agreement:** two people label the same items. **Intra-annotator:** same person re-labels later, blind. Report which one you have.
- **Cohen's kappa:** agreement on categorical labels corrected for chance: κ = (p_o − p_e) / (1 − p_e), where p_o is observed agreement and p_e is agreement expected from each annotator's label frequencies.
- For set-valued labels (edges), use **F1 between annotators' edge sets**.
- **Adjudication:** resolve disagreements with a recorded ruling; update guidelines; re-label affected items.
- Model pre-labels: speed up but anchor annotators; measure pre-label precision and keep the tag.
**Worked example:** annotator A finds 40 edges in a model, B finds 38; 36 shared. Precision of B vs A = 36/38, recall = 36/40, F1 ≈ 0.92.
**Pitfalls:** writing guidelines after seeing disagreements only; reporting raw agreement without chance correction; hiding uncertain items.
**Self-check**
1. Why correct agreement for chance? Compute κ for p_o = 0.9, p_e = 0.5.
2. Why is F1 used for edge sets rather than kappa?
3. What's the risk of model pre-labelling and how do you measure it?
**Go deeper:** Artstein & Poesio, "Inter-Coder Agreement for Computational Linguistics" (survey).

### G11 Graph evaluation metrics
**Why it matters here:** E1 scores lineage graphs against truth.
**Core ideas**
- Treat each graph as a set of edges after **normalising names** (case, quoting, schema defaults, namespaces). Bad normalisation silently destroys scores.
- Precision = |captured ∩ true| / |captured|; recall = |captured ∩ true| / |true|; F1 = harmonic mean.
- **Micro vs macro:** micro pools all edges (big jobs dominate); macro averages per job/Dag (each counts equally). Report both.
- **Stratify:** per operator type, per SQL construct, per tier.
- Matching attributes: an edge can match on endpoints but have the wrong transformation type — report type accuracy separately on matched edges.
- Path-level metrics: for impact analysis, what matters is whether the downstream *set* of a node is right (reachability), not each edge.
- **Clustering in CIs:** edges from the same job are correlated; bootstrap by job, not by edge.
**Worked example:** true edges {a→x, b→x, c→y}; captured {a→x, b→x, b→y, d→y}. Precision 2/4, recall 2/3.
**Pitfalls:** scoring before normalisation; reporting only micro F1; edge-level bootstrap with clustered data.
**Self-check**
1. Compute P/R/F1 for the worked example.
2. When would macro and micro F1 disagree strongly?
3. Why might edge F1 be high while impact-analysis answers are wrong?
4. Why bootstrap by job?
**Go deeper:** any IR evaluation text (precision/recall); Efron & Tibshirani on bootstrap (see G28).

---

## Milestone M2

### G12 SQL front-end compilation
**Why it matters here:** the lineage engine is a compiler front-end for SQL.
**Core ideas**
- **Tokenizer (lexer):** turns text into tokens (keywords, identifiers, literals, operators). Handles quoting (`"Col"` vs `col`), comments, dialect differences.
- **Parser:** turns tokens into an **AST** (abstract syntax tree): nodes like Select, From, Join, Column, Alias, Function, Subquery, CTE.
- **Generator:** turns an AST back into SQL (possibly another dialect = transpiling).
- **sqlglot:** Python library doing tokenize → parse → (optimize) → generate across many dialects. You'll walk its AST and use its optimizer passes.
- AST traversal: visitor pattern / recursive walk; find all Column nodes, all Table nodes, the projection list of each SELECT.
- Dialects differ in quoting, case folding, functions and syntax (Postgres folds unquoted identifiers to lowercase; Snowflake folds to uppercase).
**Worked example:** `SELECT o.price * o.qty AS revenue FROM orders o` → Select(expressions=[Alias(Mul(Column(price, table=o), Column(qty, table=o)), revenue)], from=Table(orders, alias=o)).
**Pitfalls:** regex-based "parsing"; ignoring case folding rules; assuming one dialect.
**Self-check**
1. What's the difference between tokens and an AST?
2. Draw the AST for `SELECT a + 1 AS b FROM t WHERE c > 0`.
3. Why does case folding matter for lineage matching?
**Go deeper:** sqlglot README and "Onboarding" docs; *Crafting Interpreters* (scanning and parsing chapters).

### G13 Name resolution & scopes
**Why it matters here:** column lineage is impossible until every column reference is bound to its true source.
**Core ideas**
- **Scope:** each SELECT (including subqueries and CTEs) is a scope with its own sources (tables, aliases, derived tables) and outputs.
- **Qualification:** rewriting every column to `table.column`, resolving aliases. Unqualified columns in a join need the schema to know which table owns them.
- **Star expansion:** `SELECT *` needs the source schema to list columns.
- **CTEs:** named subqueries; a CTE can shadow a real table name; recursive CTEs exist.
- **Derived tables and subqueries:** outputs of an inner scope become sources for the outer scope; lineage chains through them.
- sqlglot's `qualify` pass (qualify tables, normalize identifiers, qualify columns, validate) plus `traverse_scope`/Scope API give you sources and columns per scope; schema is supplied as a mapping (from the crawler).
- Fail-closed: if a column can't be resolved, mark it unresolved; never guess.
**Worked example:** `WITH paid AS (SELECT id, amount FROM payments WHERE status='paid') SELECT c.name, p.amount FROM customers c JOIN paid p ON c.id = p.id` → `amount` resolves through scope `paid` to `payments.amount`; `name` to `customers.name`; filter on `payments.status` is indirect.
**Pitfalls:** resolving without a schema and silently guessing; forgetting CTE shadowing; losing aliases across scopes.
**Self-check**
1. Why can't you resolve `SELECT id FROM a JOIN b USING (...)`-style unqualified columns without a schema?
2. How does a CTE change the scope graph?
3. What should the engine do with an unresolvable column, and why?
**Go deeper:** sqlglot optimizer docs (qualify, scope); compiler texts on symbol tables.

### G14 Column lineage derivation
**Why it matters here:** this is the core algorithm of C3.
**Core ideas**
- For each output column of a statement, trace its expression back through scopes to source columns.
- Classify each edge: **identity** (passthrough), **transformation** (computed from), **aggregation** (SUM, COUNT…), and indirect kinds: **filter** (WHERE/HAVING), **join** (join keys), **group by**, **sort**, **window** (partition/order keys), **conditional** (CASE conditions).
- Statement types: SELECT, CREATE TABLE AS, INSERT…SELECT, UPDATE, MERGE, set operations (UNION — each branch contributes).
- Multi-statement scripts: chain lineage across statements (temp tables).
- **Confidence:** lower when schema was missing, star expansion guessed, or dialect features unsupported.
- Compare with the OpenLineage columnLineage facet structure so outputs are interoperable.
**Worked example:** `SELECT seller_id, SUM(price) AS gmv FROM items WHERE status='delivered' GROUP BY seller_id` → `gmv ← items.price (aggregation)`, `gmv ← items.status (filter, indirect)`, `gmv ← items.seller_id (group by, indirect)`, `seller_id ← items.seller_id (identity)`.
**Pitfalls:** only producing direct edges; dropping UNION branches; treating COUNT(*) as depending on no columns.
**Self-check**
1. List the edges for the worked example and classify each.
2. How do you handle `UNION ALL` in lineage?
3. When should confidence drop?
**Go deeper:** sqllineage design docs; OpenLineage columnLineage facet schema.

### G15 Table formats & Apache Iceberg
**Why it matters here:** Iceberg is the metadata store and gives time travel.
**Core ideas**
- A **table format** is a specification for organising data files plus metadata so many engines can treat files on storage as a table with ACID semantics.
- Iceberg metadata tree: **catalog** points to the current **metadata file** (JSON: schema, partition spec, snapshots) → each **snapshot** points to a **manifest list** → **manifests** list **data files** (e.g. Parquet) with stats.
- Commits are atomic swaps of the catalog pointer (optimistic concurrency).
- **Snapshots** enable **time travel**: read the table as of a snapshot id or timestamp.
- **Schema evolution** uses field IDs, so renames and added columns don't break old files.
- Hidden partitioning; partition evolution.
- PyIceberg: Python library; a SQL catalog backed by SQLite works locally; DuckDB can read Iceberg tables.
- Maintenance: expiring snapshots and compacting small files (append-heavy workloads create many small files).
**Worked example:** append facts each ingest; snapshot 41 = state after Monday's run. Query `edges` as of snapshot 41 to answer "what did lineage look like Monday?".
**Pitfalls:** confusing snapshot time (when recorded) with when a fact was true in the world (see G16); never compacting.
**Self-check**
1. Walk the read path from catalog to data files.
2. Why do field IDs make renames safe?
3. What does an atomic commit protect against?
4. Time travel answers "what did we record at time T". What doesn't it answer?
**Go deeper:** Apache Iceberg spec (table spec); PyIceberg docs.

### G16 Logs, event sourcing & bitemporality
**Why it matters here:** facts are append-only; you need both "when true" and "when known".
**Core ideas**
- **Append-only log:** never update in place; new facts supersede old ones. Current state is a **projection** (fold over the log).
- **Event sourcing:** the log of changes is the source of truth; views are rebuilt from it.
- **Bitemporal data:** two time axes. **Valid time** (when the fact was true in the world: `valid_from/valid_to`) and **transaction/recorded time** (when the system learned it: `recorded_at`).
- Lets you ask: "what did we believe on Tuesday about Monday?" — crucial for judging an agent's answer fairly given what it could have known.
- Corrections are new facts, not edits.
**Worked example:** a lineage edge is true from 1 Mar (pipeline change) but only captured on 5 Mar. An agent answering on 3 Mar couldn't know it; bitemporal queries make that visible.
**Pitfalls:** one timestamp doing two jobs; deleting "wrong" facts (destroys audit).
**Self-check**
1. Define valid time and recorded time with an example where they differ.
2. Write the query idea for "edges believed true at recorded time R about valid time V".
3. Why does an append-only design help audits and debugging?
**Go deeper:** DDIA ch.11 ("event sourcing"); Snodgrass on temporal databases (overview).

### G17 Graph queries in SQL
**Why it matters here:** impact analysis is graph reachability over the edges table.
**Core ideas**
- **Recursive CTE:** anchor query + recursive step; computes reachability (downstream/upstream).
- Depth limits and **cycle detection** (track visited path; lineage can have cycles across runs/tables updated in place).
- Directed traversal: downstream = follow src→dst; upstream = reverse.
- Filtering by provenance, confidence, edge kind, and time (G16) inside traversal.
- Performance: index or pre-compute adjacency; DuckDB handles recursive CTEs well at this scale.
**Worked example:**
```sql
WITH RECURSIVE down(id, depth) AS (
  SELECT dst_id, 1 FROM edges WHERE src_id = 'orders.price'
  UNION
  SELECT e.dst_id, d.depth + 1 FROM edges e JOIN down d ON e.src_id = d.id WHERE d.depth < 10
) SELECT * FROM down;
```
**Pitfalls:** UNION ALL without cycle guard (infinite loop); ignoring time filters.
**Self-check**
1. Why does `UNION` (not `UNION ALL`) help with cycles here, and when isn't it enough?
2. Write upstream traversal by changing one join.
3. How do you restrict traversal to edges valid at time T?
**Go deeper:** DuckDB docs "Recursive CTEs".

### G18 Search basics
**Why it matters here:** discovery agents search the catalog.
**Core ideas**
- **Inverted index:** term → list of documents containing it.
- **Tokenisation, stemming, stop words.**
- **BM25:** ranking by term frequency (saturating), inverse document frequency, and length normalisation.
- Lexical vs semantic (embedding) search; hybrid combines both. Tributary starts lexical (DuckDB FTS) — cheap and explainable.
- Evaluate search: precision@k, recall@k, MRR, with judged queries from truth.
**Worked example:** query "late deliveries" should rank `fct_deliveries.is_late` and the glossary term "late delivery rate" top.
**Pitfalls:** indexing only names, not descriptions; no evaluation set.
**Self-check**
1. What does IDF reward and why?
2. Why does BM25 saturate term frequency?
3. Define MRR.
**Go deeper:** Manning, Raghavan & Schütze, *Introduction to Information Retrieval* ch.1, 6, 11.

---

## Milestone M3

### G19 Durable execution & Temporal
**Why it matters here:** ingestion workflows must survive crashes without duplicating facts; and contrasting Temporal with Airflow deepens both.
**Core ideas**
- **Durable execution:** a workflow's progress is persisted as an **event history**; after a crash, the workflow is **replayed** from history to rebuild its state and continue.
- **Workflow vs activity:** workflow code must be **deterministic** (no random, no direct time, no I/O) because it is replayed; side effects live in **activities**, which are retried and must be idempotent.
- Retries with backoff, timeouts (start-to-close, schedule-to-close), heartbeats for long activities.
- Signals and queries: send data into a running workflow; read its state.
- Versioning workflow code safely while old executions are still running.
- **Airflow vs Temporal:** Airflow schedules batch DAGs on time/data intervals and tracks task state in a DB; Temporal runs long-lived, code-defined workflows with replay. Airflow is about *when and in what order*; Temporal is about *never losing progress inside a process*.
**Worked example:** `IngestRunWorkflow(run_id)`: activity `fetch_events` → activity `parse_sql` → activity `append_facts`. Kill the worker after `parse_sql`; on restart, history shows the first two completed; only `append_facts` runs, and it's idempotent by fact key.
**Pitfalls:** calling `datetime.now()` or random in workflow code; non-idempotent activities; huge payloads in history.
**Self-check**
1. Why must workflow code be deterministic?
2. Where do side effects belong and what property must they have?
3. Explain replay after a crash step by step.
4. One problem Airflow solves better and one Temporal solves better.
**Go deeper:** Temporal docs "Workflows", "Activities", "Determinism".

### G20 Local LLMs & structured output
**Why it matters here:** all agents run on free local models.
**Core ideas**
- **Ollama:** runs open-weight models locally behind an HTTP API; models are pulled by name and tag; record the digest for reproducibility.
- **Quantization:** lower-precision weights (e.g. 4-bit) cut memory and speed up inference at some quality cost.
- **Context window:** max tokens of prompt+output; long lineage subgraphs can overflow it.
- **Decoding:** temperature 0 (greedy) for evaluation; set seeds where supported; still expect some nondeterminism — measure it with repeats.
- **Structured output:** constrain output to a JSON schema (grammar-constrained decoding, if supported by the runtime) or validate and retry. Always validate with a schema library.
- **Tool calling** with small models is brittle: keep tool sets small and descriptions crisp.
- Prompt hashing: store a hash of every prompt template version with results.
**Worked example:** PII classifier prompt receives column name, type, 5 sample values (synthetic), table description → returns `{"pii": true, "type": "email", "confidence": 0.82}` validated by schema.
**Pitfalls:** comparing results across model versions without noting it; trusting self-reported confidence without calibration (G22).
**Self-check**
1. What does quantization trade off?
2. Why temperature 0 plus repeats rather than temperature 0 alone?
3. Two ways to get valid JSON from a model, and their failure modes.
**Go deeper:** Ollama docs; Chip Huyen, *AI Engineering* (sampling, structured outputs chapters).

### G21 Human-in-the-loop & provenance design
**Why it matters here:** agent-written metadata must never be confused with verified metadata.
**Core ideas**
- **Provenance labels** on every fact (declared, extracted-ol, parsed-sql, query-log, runtime, crawled, agent-suggested, human-approved).
- **Review queues:** agent suggestions wait for human decisions; record who, when, and the decision.
- **Confidence thresholds:** auto-route low-confidence suggestions to review; never auto-approve sensitive classes (PII).
- **Automation bias:** humans over-trust suggestions; mitigate by showing evidence and sometimes hiding the suggestion.
- **Lineage of metadata itself:** which agent/model/prompt produced a fact.
**Worked example:** an agent tags `customers.phone` as PII (0.9) → queued; reviewer approves → new fact `human-approved` superseding `agent-suggested`, both kept.
**Pitfalls:** overwriting instead of superseding; mixing approved and suggested facts in agent context without labels.
**Self-check**
1. Why keep both the suggestion and the approval as separate facts?
2. What is automation bias, and one mitigation?
3. Which classes should never auto-approve, and why?
**Go deeper:** W3C PROV overview; literature on automation bias in decision support.

### G22 Classifier evaluation & calibration
**Why it matters here:** E3 scores enrichment agents; E7 measures confident wrong answers.
**Core ideas**
- Confusion matrix; precision, recall, F1; per-class and macro/micro averages; class imbalance (most columns aren't PII).
- PR curves (better than ROC under imbalance).
- **Calibration:** among predictions with confidence 0.8, about 80% should be correct. **Reliability diagram** (binned confidence vs accuracy). **ECE** (expected calibration error) = weighted average |accuracy − confidence| over bins.
- Verbalised confidence from LLMs is often poorly calibrated; measure, don't assume.
- Selective prediction: answer only above a threshold; report coverage vs accuracy.
**Worked example:** 100 columns, 10 truly PII. Agent flags 12, 8 correct → precision 0.67, recall 0.8.
**Pitfalls:** accuracy on imbalanced data (always "not PII" = 90%); too few items per calibration bin.
**Self-check**
1. Why is accuracy misleading for PII detection?
2. Compute ECE for two bins: (conf 0.9, acc 0.6, 50 items), (conf 0.5, acc 0.5, 50 items).
3. What does a coverage–accuracy curve show?
**Go deeper:** Guo et al., "On Calibration of Modern Neural Networks".

---

## Milestone M4

### G23 Classification propagation
**Why it matters here:** PII tags flow along lineage; wrong lineage leaks or loses them.
**Core ideas**
- **Propagation:** if a source column is PII and a target column is derived from it, the target may inherit the tag.
- **Rules by transformation type:** identity → propagate; transformation (e.g. hashing, truncation) → depends (hashed email is still linkable); aggregation (COUNT) → usually stop; filter/join (indirect) → usually don't tag the output column, but the row set may still be sensitive.
- **Over-propagation** (tags everything, blocks useful work) vs **under-propagation** (leaks).
- Propagation is only as good as lineage: missing edges → under-propagation; false edges → over-propagation.
- Explainability: every propagated tag records the path that produced it.
**Worked example:** `customers.email → stg_customers.email (identity) → mart_marketing.email_hash (sha256)`. Policy: hashing keeps tag `pii:linkable`. A missing edge at step 2 means the marketing export is untagged.
**Pitfalls:** treating propagation as table-level; no path explanation; silent propagation through aggregations.
**Self-check**
1. Should a COUNT of emails be PII? Why or why not?
2. How does a missing lineage edge become a compliance failure?
3. Why record the propagation path?
**Go deeper:** vendor-neutral articles on tag propagation in data catalogs; GDPR concepts of pseudonymisation vs anonymisation.

### G24 Access control
**Why it matters here:** the MCP server enforces policy on every agent call.
**Core ideas**
- **RBAC** (roles → permissions) vs **ABAC** (rules over attributes of subject, resource, action, environment). ABAC fits tag-based policies ("deny read if resource has tag PII and subject.purpose = marketing").
- **PDP vs PEP:** policy decision point evaluates; policy enforcement point (your MCP server) asks and enforces. Keep them separate.
- **Default deny**, least privilege, explicit allow.
- Policy conflicts: deny-overrides vs permit-overrides combining algorithms.
- **Audit log:** every decision with inputs, matched policies and outcome; append-only.
- Column-level and row-level controls; masking as an alternative to denial.
**Worked example:** marketing agent asks `run_readonly_sql("select email from customers")` → PEP extracts resources (customers.email with tag PII) → PDP: deny → audit row → agent receives a structured denial.
**Pitfalls:** enforcing on table names but not on columns in SQL; parsing SQL for enforcement without the lineage engine's resolution (aliases bypass).
**Self-check**
1. RBAC vs ABAC: when is each enough?
2. Why separate PDP and PEP?
3. How could `SELECT e AS x FROM (SELECT email AS e FROM customers)` bypass a naive check?
**Go deeper:** NIST SP 800-162 (ABAC guide); XACML concepts.

### G25 Model Context Protocol (MCP)
**Why it matters here:** the context server speaks MCP; agents are MCP clients.
**Core ideas**
- MCP standardises how applications provide context and tools to models. Roles: **host** (the app), **client** (connection inside the host), **server** (exposes capabilities).
- Server capabilities: **tools** (callable functions with JSON-schema inputs), **resources** (readable data identified by URIs), **prompts** (templates).
- Protocol: JSON-RPC 2.0 messages; lifecycle with initialization and capability negotiation; transports include stdio and streamable HTTP.
- **Tool surface design:** names, descriptions and argument schemas shape what the model calls; overlapping or vague tools cause wrong selections; too many tools cost context.
- Security: treat tool inputs as untrusted; authorise every call; avoid returning secrets; beware prompt injection via returned content.
**Worked example:** tool `get_lineage(asset: str, direction: "up"|"down", depth: int ≤ 5, as_of?: datetime)` returns nodes and edges with provenance and confidence.
**Pitfalls:** one giant "do anything" tool; returning unlabelled mixed-provenance facts; no per-call authorization.
**Self-check**
1. Tools vs resources: when to use each?
2. What happens during initialization and why does capability negotiation matter?
3. Name two tool-surface mistakes and their effects on agents.
**Go deeper:** MCP specification and Python SDK docs.

### G26 OpenTelemetry & GenAI semantic conventions
**Why it matters here:** agent behaviour is traced and joined to lineage.
**Core ideas**
- **Traces** consist of **spans** (named, timed operations with attributes) linked by parent–child relationships; **context propagation** carries trace ids across calls.
- Signals: traces, metrics, logs. SDK creates telemetry; exporters send it (OTLP) to backends like Jaeger.
- **GenAI semantic conventions** define span names and attributes for model calls and agent operations (e.g. agent invocation and tool execution spans, `gen_ai.*` attributes such as model name and token usage). They are still evolving; pin the version you follow.
- **Joining traces to lineage:** put the lineage run id in span attributes and the trace/span id in the lineage event (a custom facet), so either can be found from the other.
**Worked example:** agent span → tool span `get_lineage` → lineage event for the access, with `otel_trace_id` facet; Jaeger shows the trace; the lakehouse shows the access edge; both link.
**Pitfalls:** high-cardinality attributes; recording prompt contents with sensitive data; assuming conventions are stable.
**Self-check**
1. What's a span and how do spans form a trace?
2. How does context propagation work across a process boundary?
3. Design the join keys between a tool-call span and a lineage event.
**Go deeper:** OpenTelemetry docs "Concepts"; GenAI semantic conventions.

---

## Milestone M5

### G27 Agent evaluation design
**Why it matters here:** E2–E7 are agent experiments.
**Core ideas**
- **Task banks from truth:** generate questions whose answers are computed by checkers from the truth manifest; avoid hand-typed answers.
- **Arms:** change one factor at a time (context source, model, fault). Paired design: same questions across arms.
- **Checkers vs judges:** deterministic checkers first; LLM judges only where unavoidable, validated against human labels, and reported separately.
- **Contamination and leakage:** agents must not see truth; questions must not be answerable from wording alone.
- **Difficulty strata:** hops, operator types, aggregation presence.
- **Nondeterminism:** repeats per item; report variance.
- Pre-specified exclusion rules (e.g. model crashes).
**Worked example:** question "Which tables break if `orders.status` is dropped?" → checker computes downstream set from truth → agent answer parsed into a set → scored by set F1 and exact match.
**Pitfalls:** tuning prompts on the test set; changing two factors at once; scoring free text by eye.
**Self-check**
1. Why paired designs?
2. When is an LLM judge acceptable and how do you validate it?
3. Give two ways leakage could occur in Tributary.
**Go deeper:** papers on evaluation methodology for LLM agents; HELM-style reporting.

### G28 Statistics for evaluation
**Why it matters here:** every claim needs uncertainty.
**Core ideas**
- **Bootstrap CI:** resample units with replacement, recompute the metric, take percentiles (or BCa). Resample at the independent unit (question, job), not the correlated sub-unit.
- **McNemar's test:** paired binary outcomes across two arms; uses only discordant pairs (b, c); exact binomial version for small counts.
- **Multiple comparisons:** many tests inflate false positives; **Benjamini–Hochberg** controls the false discovery rate: sort p-values, find largest k with p_(k) ≤ (k/m)q.
- **Effect sizes** over p-values; report CIs for differences.
- **Power / sample size:** how many questions to detect a given accuracy difference; decide before running.
- **Preregistration:** hypotheses, metrics and analysis fixed in advance; deviations reported.
**Worked example:** 200 questions; true-context arm right on 150, captured on 120; discordant: 40 right-only-true, 10 right-only-captured → McNemar uses 40 vs 10.
**Pitfalls:** bootstrapping clustered items as independent; p-hacking through many metrics; reporting only significant results.
**Self-check**
1. Why does McNemar ignore concordant pairs?
2. Apply BH to p = [0.01, 0.02, 0.03, 0.2] at q = 0.05.
3. What's wrong with bootstrapping edges when edges cluster by job?
**Go deeper:** Efron & Tibshirani, *An Introduction to the Bootstrap*; Benjamini & Hochberg (1995).

### G29 Fault injection & robustness
**Why it matters here:** E7 asks which metadata faults agents notice.
**Core ideas**
- **Fault model:** an explicit list of fault types, each with a mechanism and expected symptom: rename, drop, type change, missing edge, false edge, stale snapshot, duplicate event, failed run reported as success, wrong tag.
- **Real vs synthetic faults:** mined from real project history vs invented; report separately.
- **Silent failure:** wrong output with no signal (high confidence, no error). The most important metric.
- **Detection:** can the agent flag inconsistencies if asked? Precision/recall of detection.
- Dose–response: increase fault rate, watch accuracy degrade.
**Worked example:** remove 10% of column edges at random → measure impact-analysis recall drop; remove only edges through PythonOperators → compare (realistic vs random faults).
**Pitfalls:** only random faults (unrealistic); not measuring confidence alongside correctness.
**Self-check**
1. Define silent failure operationally for Tributary.
2. Why compare realistic and random fault distributions?
3. What's a dose–response curve and what does a cliff in it mean?
**Go deeper:** chaos engineering principles; robustness evaluation literature for ML systems.

### G30 Context engineering & compaction
**Why it matters here:** E6 tests how much lineage context agents need.
**Core ideas**
- **Context budget:** tokens are finite and costly; more context can hurt (distraction, lost-in-the-middle effects).
- Strategies: full subgraph, k-hop retrieval, summarisation/compaction, tool-based on-demand access.
- **Compaction loss:** summarisation drops facts; measure which facts (from truth) vanish and whether answers depended on them.
- Ordering and formatting matter: structured (tables/JSON) vs prose.
- Provenance should survive compaction (or the agent can't weigh facts).
**Worked example:** a 300-edge subgraph (12k tokens) vs a 1k-token summary vs `get_lineage` tool calls; compare accuracy and tokens.
**Pitfalls:** comparing arms with different information content without measuring it; summaries that drop provenance labels.
**Self-check**
1. Why can more context reduce accuracy?
2. How do you measure what a compaction destroyed?
3. When is tool-based access better than pre-loaded context?
**Go deeper:** research on long-context degradation ("lost in the middle"); writing on context engineering for agents.

---

## Milestone M6

### G31 Visualization & client-side processing
**Why it matters here:** the playground is how most people meet the project.
**Core ideas**
- **Graph layout:** force-directed (physics simulation) vs layered/hierarchical (Sugiyama-style, good for DAGs). Lineage reads best layered left→right.
- **Rendering:** SVG for small graphs; Canvas/WebGL for thousands of nodes. three.js for 3D; use 3D only where it adds meaning.
- **Encoding:** colour = provenance, line style = confidence, highlight = blast radius; legends always.
- **Web workers:** parse large files off the main thread; nothing uploaded.
- **Accessibility:** colour-blind-safe palettes, keyboard navigation, text alternatives.
- Static export: precompute layouts at build time for speed.
**Worked example:** break-the-pipeline: user drops `orders.status`; two overlaid highlights (true vs captured downstream); diff list beside the graph.
**Pitfalls:** hairball graphs; 3D for decoration; colour as the only signal.
**Self-check**
1. When is a layered layout better than force-directed?
2. Why use a web worker for the health report?
3. What must every visual encoding have to be honest?
**Go deeper:** Tamara Munzner, *Visualization Analysis and Design*; d3 and three.js docs.

### G32 Research writing & reporting
**Why it matters here:** the result has to be believed by engineers and researchers.
**Core ideas**
- Lead with the question and the headline number with its CI and tier.
- **Claims ladder:** observed → measured → replicated → general. Only claim what your data supports.
- **Threats to validity:** internal (bugs, leakage), construct (does the metric measure what you mean?), external (does a small Estate generalise?).
- Figures: one message each; uncertainty shown.
- Reproducibility section: commit, data hashes, models, seeds, commands.
- Negative and null results are results.
**Self-check**
1. Write one sentence reporting E2 properly (number, CI, tier, model).
2. Name one threat of each validity type for Tributary.
3. Why report null results?
**Go deeper:** "Ten simple rules" papers on scientific writing; ML reproducibility checklists.
