# Tributary commands (CLAUDE.md). Names are stable; targets not built yet fail loudly instead of doing nothing.
# Windows: run with `mingw32-make <target>` from Git Bash (Airflow itself runs in Docker, ADR-002).

SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

ifeq ($(OS),Windows_NT)
  PY := .venvs/core/Scripts/python.exe
  DBT := .venvs/dbt/Scripts/dbt.exe
  BOOT_PY := python
else
  PY := .venvs/core/bin/python
  DBT := .venvs/dbt/bin/dbt
  BOOT_PY := python3
endif

.PHONY: help setup setup-python warehouse check lint types test test-integration drift estate data-audit run ingest score score-e3 web

help:
	@echo "setup        build pinned Python envs and verify pinned Docker images (needs Docker running)"
	@echo "setup-python Python envs only"
	@echo "check        lint + types + offline tests + drift (spec references, pins)"
	@echo "warehouse    start the Postgres service (docker compose)"
	@echo "estate       build the Estate without Airflow: raw load, PII, dbt, task SQL, truth manifest"
	@echo "data-audit   every DQ gate; fails while any gate fails or is not built (DQ1-DQ7 built)"
	@echo "test-integration  tests that need Docker and raw/olist"
	@echo "run          run every Estate Dag on Airflow (Docker) and capture OpenLineage events"
	@echo "score        E1 scoring of captured lineage; refuses until docs/experiments/E1_lineage_accuracy.md is registered"
	@echo "web          export the metadata snapshot (no rows) and build the static playground into web/dist"

setup:
	$(BOOT_PY) -m tools.setup_env

setup-python:
	$(BOOT_PY) -m tools.setup_env --skip-docker

check: lint types test drift
	@echo "make check: PASS"

lint:
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .

types:
	$(PY) -m mypy

test:
	$(PY) -m pytest -m "not docker" -q

test-integration: warehouse
	$(PY) -m pytest -m docker -q

warehouse:
	docker compose up -d --wait warehouse

# "Schema drift" for now: spec references (DQ7 subset) and installed packages vs docs/pins/.
# Warehouse schema drift against the spec joins this target when the Estate generator exists.
drift:
	$(PY) -m estate.checks.spec_refs estate/spec
	$(BOOT_PY) -m tools.setup_env --verify-only --skip-docker

# Slice 5 adds the same steps as Airflow Dags (make run).
estate: warehouse
	$(PY) -m estate.load.raw
	$(PY) -m estate.pii.inject
	$(DBT) build --project-dir estate/dbt --profiles-dir estate/dbt --quiet
	$(PY) -m estate.tasks
	$(PY) -m estate.generator.manifest

data-audit: warehouse
	$(PY) -m estate.checks.data_audit

run:
	$(PY) -m tools.run_estate

ingest: warehouse
	$(PY) -m workflows.ingest

score-e3:
	$(PY) -m estate.score.e3 --run $(RUN)  # RUN = path of a results/enrichment run record

score:
	$(PY) -m estate.score.e1

web:  ## export the metadata snapshot (no rows, ADR-007) and build the static playground into web/dist
	$(PY) -m tools.export_web
	cd web && npm ci --no-audit --no-fund && npm run build
