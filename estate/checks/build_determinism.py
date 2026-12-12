"""DQ11 for staging and marts (DATA.md §4): the same inputs build the same derived tables, and the warehouse holds them.

Every raw and PII input table is copied from the warehouse into a scratch database. Every derived table is
then built twice there, each time from the inputs alone (one transaction per build, rolled back), using the
SQL that really builds it: dbt's compiled models, then the task SQL (the same builders DQ8 uses). The two
builds must give identical column hashes, and the warehouse must match them.

The warehouse is only read (COPY out and hashing), never written or locked for writing. DQ8 rebuilds inside
the warehouse and rolls back, which holds exclusive locks while agents may be querying; this check does not.
Columns with no inputs (run timestamps, literals) are left out, as in DQ8. An append-only table (the spec's
`materialized: append_only`) gains a row on every run, so for it the distinct values are compared: every row the
warehouse logged must be one a fresh build logs.

    python -m estate.checks.build_determinism    # prints the result as JSON
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

import psycopg
import yaml
from psycopg import sql

from estate.checks.perturbation import builders, column_hashes, no_input_columns
from estate.dbt_compile import compile_dbt
from estate.generator.manifest import build_manifest
from tools.config import Config, load_config, path_of, warehouse_dsn

INPUT_LAYERS = ("raw", "pii")


def strip_database(code: str, dbname: str) -> str:
    """dbt qualifies relations as "db"."schema"."table"; Postgres cannot reach another database, so drop the
    database part. Only a quoted identifier followed by two more quoted identifiers is touched."""
    return re.sub(rf'"{re.escape(dbname)}"\.(?="[^"]+"\."[^"]+")', "", code)


def append_only_tables(spec_dir: Path) -> set[str]:
    models = yaml.safe_load((spec_dir / "models.yaml").read_text(encoding="utf-8"))["models"]
    return {m["name"] for m in models if m.get("materialized") == "append_only"}


def distinct_hashes(conn: psycopg.Connection[Any], datasets: list[dict[str, Any]]) -> dict[str, str]:
    """md5 of each column's distinct values, in the same encoding as column_hashes."""
    out: dict[str, str] = {}
    for d in datasets:
        schema, _, table = d["name"].partition(".")
        for c in d["columns"]:
            q = sql.SQL(
                "select md5(string_agg(v, '|' order by v collate \"C\"))"
                " from (select distinct coalesce({c}::text, '<null>') as v from {t}) s"
            ).format(c=sql.Identifier(c["name"]), t=sql.Identifier(schema, table))
            row = conn.execute(q).fetchone()
            out[f"{d['name']}.{c['name']}"] = (row[0] if row else None) or "<empty>"
    return out


def hashes(
    conn: psycopg.Connection[Any], derived: list[dict[str, Any]], append_only: set[str], skip: set[str]
) -> dict[str, str]:
    out = column_hashes(conn, derived)
    out.update(distinct_hashes(conn, [d for d in derived if d["name"] in append_only]))
    return {k: v for k, v in out.items() if k not in skip}


def scratch_dsn(cfg: Config) -> str:
    return re.sub(r"dbname=\S+", f"dbname={cfg['warehouse']['scratch_dbname']}", warehouse_dsn(cfg))


def recreate_scratch(cfg: Config) -> None:
    name = sql.Identifier(cfg["warehouse"]["scratch_dbname"])
    with psycopg.connect(warehouse_dsn(cfg), autocommit=True) as admin:
        admin.execute(sql.SQL("drop database if exists {} with (force)").format(name))
        admin.execute(sql.SQL("create database {}").format(name))


def drop_scratch(cfg: Config) -> None:
    name = sql.Identifier(cfg["warehouse"]["scratch_dbname"])
    with psycopg.connect(warehouse_dsn(cfg), autocommit=True) as admin:
        admin.execute(sql.SQL("drop database if exists {} with (force)").format(name))


def copy_inputs(live: psycopg.Connection[Any], scratch: psycopg.Connection[Any], tables: list[str]) -> dict[str, int]:
    """Copy each input table with its exact column types (from the warehouse catalog) and every row, unchanged."""
    rows: dict[str, int] = {}
    for name in tables:
        schema, _, table = name.partition(".")
        cols = live.execute(
            b"select a.attname, format_type(a.atttypid, a.atttypmod) from pg_attribute a"
            b" join pg_class c on c.oid = a.attrelid join pg_namespace n on n.oid = c.relnamespace"
            b" where n.nspname = %s and c.relname = %s and a.attnum > 0 and not a.attisdropped order by a.attnum",
            (schema, table),
        ).fetchall()
        if not cols:
            raise RuntimeError(f"{name} is not in the warehouse (run make estate)")
        ident = sql.Identifier(schema, table)
        scratch.execute(sql.SQL("create schema if not exists {}").format(sql.Identifier(schema)))
        scratch.execute(
            sql.SQL("create table {} ({})").format(
                ident, sql.SQL(", ").join(sql.SQL("{} {}").format(sql.Identifier(c), sql.SQL(t)) for c, t in cols)
            )
        )
        with (
            live.cursor().copy(sql.SQL("copy {} to stdout").format(ident)) as out,
            scratch.cursor().copy(sql.SQL("copy {} from stdin").format(ident)) as inp,
        ):
            for chunk in out:
                inp.write(chunk)
        n = scratch.execute(sql.SQL("select count(*) from {}").format(ident)).fetchone()
        rows[name] = int(n[0]) if n else 0
    scratch.commit()
    return rows


def compare(first: dict[str, str], second: dict[str, str], live: dict[str, str]) -> list[str]:
    """Problems, one per table: columns where the two builds disagree, then columns where the warehouse differs."""
    problems: list[str] = []

    def by_table(keys: set[str]) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for k in sorted(keys):
            t, _, c = k.rpartition(".")
            out.setdefault(t, []).append(c)
        return out

    unstable = {k for k in first if first[k] != second.get(k)}
    for t, cs in by_table(unstable).items():
        problems.append(f"{t}: two builds from the same inputs differ on {cs}")
    stale = {k for k in first if k not in unstable and first[k] != live.get(k)}
    for t, cs in by_table(stale).items():
        problems.append(f"{t}: the warehouse differs from a fresh build on {cs} (rerun make estate)")
    return problems


def check(cfg: Config) -> tuple[list[str], dict[str, Any]]:
    t0 = time.perf_counter()
    spec_dir = path_of(cfg, "spec_dir")
    manifest = build_manifest(spec_dir)
    dbt_manifest = compile_dbt()
    dbname = str(cfg["warehouse"]["dbname"])
    for node in dbt_manifest["nodes"].values():
        if node["resource_type"] == "model":
            node["compiled_code"] = strip_database(node["compiled_code"], dbname)
    order = builders(dbt_manifest)
    built = {b.name for b in order}
    derived = [d for d in manifest["datasets"] if d["name"] in built]
    inputs = sorted(d["name"] for d in manifest["datasets"] if d["layer"] in INPUT_LAYERS)
    skip = no_input_columns(spec_dir)
    append_only = append_only_tables(spec_dir)
    metrics: dict[str, Any] = {
        "derived_tables": len(derived),
        "input_tables": len(inputs),
        "append_only": sorted(append_only),
    }

    recreate_scratch(cfg)
    try:
        with psycopg.connect(warehouse_dsn(cfg)) as live, psycopg.connect(scratch_dsn(cfg)) as scratch:
            live.read_only = True
            metrics["input_rows"] = sum(copy_inputs(live, scratch, inputs).values())
            for schema in sorted({d["name"].partition(".")[0] for d in derived}):
                scratch.execute(sql.SQL("create schema if not exists {}").format(sql.Identifier(schema)))
            scratch.commit()

            def build() -> dict[str, str]:
                with scratch.transaction(force_rollback=True):
                    for b in order:
                        b.run(scratch)
                    return hashes(scratch, derived, append_only, skip)

            first, second = build(), build()
            live_hashes = hashes(live, derived, append_only, skip)
            live.rollback()
    finally:
        drop_scratch(cfg)
    metrics["columns_compared"] = len(first)
    metrics["build_sha256"] = hashlib.sha256(json.dumps(first, sort_keys=True).encode()).hexdigest()
    metrics["seconds"] = round(time.perf_counter() - t0, 1)
    return compare(first, second, live_hashes), metrics


def main() -> int:
    problems, metrics = check(load_config())
    print(json.dumps({"problems": problems, "metrics": metrics}, indent=2, sort_keys=True))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
