"""Write the synthetic PII tables (`pii.*`) into the warehouse (`make estate`).

    python -m estate.pii.inject

Reads the source ids from the raw layer, generates rows with `estate.pii.generate`, and replaces each
`pii.*` table in one transaction. The raw layer is never modified. Each injection is logged in
`pii._injection_log` with the generator settings and the content hash, which DQ11 compares.
"""

from __future__ import annotations

import sys
from typing import Any

import psycopg
import yaml
from psycopg import sql

from estate.pii.generate import generate_table, rows_sha256
from tools.config import Config, load_config, path_of, warehouse_dsn


def load_pii_spec(cfg: Config) -> dict[str, Any]:
    spec: dict[str, Any] = yaml.safe_load((path_of(cfg, "spec_dir") / "pii.yaml").read_text(encoding="utf-8"))
    return spec


def column_names(table: dict[str, Any]) -> list[str]:
    return [table["key"]] + [c["name"] for c in table["columns"]]


def source_ids(conn: psycopg.Connection[Any], table: dict[str, Any]) -> list[str]:
    src_table, _, src_col = table["source_keys"].rpartition(".")
    schema, _, name = src_table.partition(".")
    with conn.cursor() as cur:
        cur.execute(
            sql.SQL("select {c} from {t} order by 1").format(c=sql.Identifier(src_col), t=sql.Identifier(schema, name))
        )
        return [r[0] for r in cur.fetchall()]


def write_table(
    conn: psycopg.Connection[Any],
    table: dict[str, Any],
    rows: list[dict[str, str]],
    gen: dict[str, Any],
    written_by: str = "make-estate",
) -> str:
    cols = column_names(table)
    digest = rows_sha256(rows, cols)
    schema, _, name = table["name"].partition(".")
    ident = sql.Identifier(schema, name)
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(sql.SQL("create schema if not exists {}").format(sql.Identifier(schema)))
        cur.execute(
            "create table if not exists pii._injection_log ("
            " injection_id bigint generated always as identity primary key, table_name text not null,"
            " rows bigint not null, content_sha256 text not null, faker_version text not null, locale text not null,"
            " seed bigint not null, written_by text not null, injected_at timestamptz not null default now())"
        )
        # Create once, then truncate and refill: dropping would break the dbt views built on this table.
        defs = sql.SQL(", ").join(sql.SQL("{} text not null").format(sql.Identifier(c)) for c in cols)
        cur.execute(
            sql.SQL("create table if not exists {} ({}, primary key ({}))").format(ident, defs, sql.Identifier(cols[0]))
        )
        cur.execute(sql.SQL("truncate {}").format(ident))
        with cur.copy(sql.SQL("copy {} ({}) from stdin").format(ident, sql.SQL(", ").join(map(sql.Identifier, cols)))) as cp:
            for r in rows:
                cp.write_row([r[c] for c in cols])
        cur.execute(
            "insert into pii._injection_log (table_name, rows, content_sha256, faker_version, locale, seed, written_by)"
            " values (%s, %s, %s, %s, %s, %s, %s)",
            (table["name"], len(rows), digest, gen["version"], gen["locale"], gen["seed"], written_by),
        )
    return digest


def inject_all(cfg: Config) -> list[tuple[str, int, str]]:
    spec = load_pii_spec(cfg)
    out = []
    with psycopg.connect(warehouse_dsn(cfg)) as conn:
        for table in spec["tables"]:
            rows = generate_table(table, source_ids(conn, table), spec["generator"])
            out.append((table["name"], len(rows), write_table(conn, table, rows, spec["generator"])))
    return out


def main() -> int:
    try:
        results = inject_all(load_config())
    except (ValueError, RuntimeError, psycopg.Error) as exc:
        print(f"FAIL pii injection: {exc}")
        return 1
    for name, n, digest in results:
        print(f"ok   {name}: {n} rows, content sha256 {digest[:12]}")
    print("PASS pii injection")
    return 0


if __name__ == "__main__":
    sys.exit(main())
