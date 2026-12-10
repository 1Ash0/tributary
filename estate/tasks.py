"""The Estate's non-dbt warehouse tasks (D7), shared by `make estate` and the Airflow Dags (slice 5).

python -m estate.tasks     # runs merge_category_daily, snapshot_kpis, log_row_counts in order
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from typing import Any

import psycopg

from estate.sql import statements
from tools.config import load_config, warehouse_dsn

ROW_COUNT_TABLE = "mart.monthly_kpis"


def run_statements(conn: psycopg.Connection[Any], name: str) -> int:
    """Run every statement of estate/sql/<name>.sql on `conn`, in order. The caller owns the transaction."""
    stmts = statements(name)
    for s in stmts:
        conn.execute(s.encode("utf-8"))
    return len(stmts)


def log_row_counts(conn: psycopg.Connection[Any], logged_ts: datetime | None = None) -> int:
    """estate_category_merge.log_row_counts: the count is computed here and bound as a parameter, so the INSERT
    names no source table (parameterized-insert); the true lineage still runs from mart.monthly_kpis."""
    row = conn.execute(b"select count(*) from mart.monthly_kpis").fetchone()
    assert row is not None
    conn.execute(b"create schema if not exists ops")
    conn.execute(
        b"create table if not exists ops.row_count_log ("
        b" logged_ts timestamptz not null, table_name text not null, row_count bigint not null,"
        b" primary key (logged_ts, table_name))"
    )
    conn.execute(
        b"insert into ops.row_count_log (logged_ts, table_name, row_count) values (%s, %s, %s)",
        (logged_ts or datetime.now(UTC), ROW_COUNT_TABLE, row[0]),
    )
    return int(row[0])


def main() -> int:
    with psycopg.connect(warehouse_dsn(load_config())) as conn:
        for name in ("merge_category_daily", "snapshot_kpis"):
            with conn.transaction():
                print(f"ok   {name}: {run_statements(conn, name)} statements")
        with conn.transaction():
            print(f"ok   log_row_counts: {log_row_counts(conn)} rows in {ROW_COUNT_TABLE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
