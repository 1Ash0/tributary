# Tributary commands (CLAUDE.md). Names are stable; targets not built yet fail loudly instead of doing nothing.
# Windows: run with `mingw32-make <target>` from Git Bash (Airflow itself runs in Docker, ADR-002).

SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

ifeq ($(OS),Windows_NT)
  PY := .venvs/core/Scripts/python.exe
  BOOT_PY := python
else
  PY := .venvs/core/bin/python
  BOOT_PY := python3
endif

.PHONY: help setup setup-python warehouse check lint types test test-integration drift estate data-audit run score web

help:
	@echo "setup        build pinned Python envs and verify pinned Docker images (needs Docker running)"
	@echo "setup-python Python envs only"
	@echo "check        lint + types + offline tests + drift (spec references, pins)"
	@echo "warehouse    start the Postgres service (docker compose)"
	@echo "estate       build the Estate: raw load, synthetic PII, truth manifest so far (M1 slices 2-3b)"
	@echo "data-audit   every DQ gate; fails while any gate fails or is not built (DQ1-DQ7 built)"
	@echo "test-integration  tests that need Docker and raw/olist"
	@echo "run score web: not built yet (M1/M6)"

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

# Grows slice by slice (M1): dbt and DQ8 (slice 4), Dags (slice 5).
estate: warehouse
	$(PY) -m estate.load.raw
	$(PY) -m estate.pii.inject
	$(PY) -m estate.generator.manifest
	@echo "make estate: raw load, PII and truth manifest; dbt and Dags are not built yet" >&2

data-audit: warehouse
	$(PY) -m estate.checks.data_audit

run score web:
	@echo "make $@: not built yet; see docs/ROADMAP.md (M1 builds run and score; M6 builds web)" >&2
	@exit 1
