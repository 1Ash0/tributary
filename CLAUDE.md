# CLAUDE.md — Tributary

Tributary is an open benchmark and simulation harness for data context layers. It runs a real-data company on real Airflow, captures lineage and metadata the way production systems do, stores it in an Iceberg metadata lakehouse, serves it to agents over MCP, and measures how often that context lies to the agents that depend on it.

**Keep this file short. Detail lives in `docs/`. Open only the doc you need.**

## Docs index
- `docs/PROJECT.md` thesis, novelty claims (unverified until M0), non-goals, success criteria
- `docs/DATA.md` **read before touching any data**: truth tiers, sources, quality gates, annotation
- `docs/ARCHITECTURE.md` components C1–C10, data flow, canonical model, interfaces, repo layout
- `docs/STACK.md` zero-cost stack, local setup, hardware limits
- `docs/EXPERIMENTS.md` E1–E7, arms, metrics, statistics, preregistration template
- `docs/ROADMAP.md` milestones M0–M6, exit criteria, gate list per milestone, cut order
- `docs/PRIOR_ART.md` M0 checklist; every novelty claim stays "unverified" until upgraded here
- `docs/LEARNING.md` the gate protocol and the gate ledger (who has passed what)
- `docs/DECISIONS.md` ADRs, append-only
- `PRIMER.md` is for Asmit, not for you. Do not paste it into answers; refer to its gate IDs.

## Commands (create in M1; keep names stable)
- `make setup` local environment (no paid services)
- `make check` lint + types + offline tests + schema drift
- `make estate` build the Estate and its truth manifest
- `make run` run Airflow Dags and capture events
- `make score` score captured metadata against truth
- `make data-audit` run every data quality gate in `docs/DATA.md`
- `make web` build the static playground

## Rules that cannot be broken
1. **Learning gates.** Before starting work on any component, check its gates in `docs/LEARNING.md`. If any gate is not marked `passed`, say in one line: "Gate Gxx (name) not passed; logged as gate debt." Then add a row to the Gate debt table in `docs/LEARNING.md` and continue (ADR-011). Do not explain the concept yourself beyond one sentence. Asmit learns from the primer; you build.
2. **Data first.** No experiment, chart or claim may use data that has not passed `make data-audit`. Every dataset has a data card in `docs/data_cards/`. Every result carries its truth tier (T1–T4, see DATA.md). Headline results use T1 or T2 only.
3. **No number without an artifact.** Every figure traces to a file under `results/` with the commit hash, data version hash, model name and seed that produced it.
4. **Lossless raw.** Raw events and raw source files are stored unchanged. Every derived fact links back to its raw source (file, offset or event id). Unknown fields are preserved and flagged, never dropped.
5. **Provenance on every fact.** Every metadata fact has exactly one provenance label: `declared`, `extracted-ol`, `parsed-sql`, `query-log`, `runtime`, `crawled`, `agent-suggested`, `human-approved`. Never merge labels silently.
6. **Truth isolation.** Agents under test must never be able to read `truth/` or anything derived from it. Enforce with separate processes and paths, and test it.
7. **Zero cost.** No paid APIs, no paid hosting, no cloud accounts with billing. LLMs run on Groq's free tier only, with no payment method attached; no Ollama (ADR-015). The key lives only in the `GROQ_API_KEY` environment variable or a gitignored `.env`. Offline tests use a recorded or stub backend, never the network. If something seems to need money, stop and ask.
8. **Preregister.** No experiment runs before its preregistration file exists in `docs/experiments/` and is committed. Negative results are reported.
9. **Small, reviewable steps.** One component slice per PR-sized change, with tests. Ask before cross-component refactors, new heavy dependencies, or deleting data.
10. **Secrets and PII.** Never commit secrets. Never use real personal data. PII in the Estate is synthetic and injected (see DATA.md).
11. **Do not mention Claude ** in the commit messages or in the contributor list at all.