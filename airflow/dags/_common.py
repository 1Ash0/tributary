"""Shared Dag settings (not a Dag). The repo is mounted at /opt/tributary and on PYTHONPATH."""

from __future__ import annotations

import os
from datetime import UTC, datetime

from airflow.sdk import Asset

START = datetime(2026, 1, 1, tzinfo=UTC)
DSN = os.environ["ESTATE_DSN"]  # libpq form, set in docker-compose.yml
SQLALCHEMY_URL = os.environ["ESTATE_SQLALCHEMY_URL"]
DBT = "/home/airflow/dbt-venv/bin/dbt"
DBT_ARGS = "--project-dir /opt/tributary/estate/dbt --profiles-dir /opt/tributary/estate/dbt"

RAW_LOADED = Asset("raw_loaded")
PII_CUSTOMERS_READY = Asset("pii_customers_ready")
PII_SELLERS_READY = Asset("pii_sellers_ready")
MARTS_READY = Asset("marts_ready")
