"""Schema crawler for C3 (provenance `crawled`): table -> {column: type} from information_schema."""

from __future__ import annotations

import psycopg

from lineage.engine import Schema

SKIP = ("pg_catalog", "information_schema", "pg_toast")


def crawl_schema(dsn: str) -> Schema:
    out: Schema = {}
    with psycopg.connect(dsn) as conn:
        rows = conn.execute(
            "select table_schema, table_name, column_name, data_type from information_schema.columns"
            " where table_schema <> all(%s) order by table_schema, table_name, ordinal_position",
            (list(SKIP),),
        ).fetchall()
    for schema, table, column, dtype in rows:
        out.setdefault(f"{schema}.{table}", {})[column] = dtype
    return out
