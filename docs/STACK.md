# STACK.md — zero-cost stack

Everything here is free and runs locally. If a step seems to need payment or a billing account, stop and ask.

| Need | Choice | Notes |
|---|---|---|
| Orchestration | Apache Airflow 3.x (pin exact version in ADR-002) | Docker Compose or `airflow standalone` |
| Warehouse | Postgres 16 (Docker) | Estate data |
| Analytics engine | DuckDB | Scoring, graph queries, Iceberg reads |
| Transformations | dbt Core + dbt-postgres | |
| Lineage format | apache-airflow-providers-openlineage | Points at Tributary's receiver |
| Reference backend (optional) | Marquez (Docker) | Only for comparison, never required |
| SQL parsing | sqlglot (pinned) | |
| Metadata lakehouse | Apache Iceberg via PyIceberg + SQLite catalog + local files | |
| Durable workflows | Temporal dev server (`temporal server start-dev`) | Cut option: plain Python retries |
| LLMs | Groq free tier, open-weight models (ADR-015; no Ollama) | Record exact model id, date and request ids per experiment; keep raw responses |
| Agent code | Plain Python or pydantic-ai; official MCP Python SDK | |
| Telemetry | OpenTelemetry SDK + Jaeger all-in-one (Docker) | |
| Data validation | pandera (or dbt tests for warehouse tables) | |
| Synthetic PII | Faker (pinned) | |
| Stats | numpy, scipy, statsmodels | |
| Frontend | React + Vite + a WebGL graph library | Static export |
| Hosting | GitHub Pages | Replays only, no live backend |
| CI | GitHub Actions (public repo) | Offline tests + mini Estate |

## Hardware
- About 16 GB RAM is comfortable for Airflow + Postgres together (models run on Groq, ADR-015). On less, run pipeline phases and model phases separately (`make run` then `make agents`).
- Model size is no longer limited by this machine (Groq, ADR-015); choose per experiment in M3 (gate G20) and record the exact model id.

## Version pinning
All versions pinned in `pyproject.toml` / lockfile and Docker image tags. Version changes are ADRs.
