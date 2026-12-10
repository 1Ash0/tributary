"""Load the raw Olist files into Postgres schema `raw`, unchanged (CLAUDE.md rule 4, DATA.md §3.1).

    python -m estate.load.raw

Lossless by construction:
- every column is TEXT, so no value is parsed, rounded or reformatted; casts happen in staging;
- bytes are streamed to `COPY ... FROM STDIN (FORMAT csv, HEADER true)`, so an unquoted empty field stays
  NULL and a quoted empty field stays '' (Postgres keeps that distinction);
- line endings (CRLF in two files, also inside quoted review text) and the UTF-8 BOM in one header are
  handled by Postgres's CSV reader, not rewritten by us.
Before loading, each file's sha256 must equal `sources.yaml` and its header must equal the declared
columns. After loading, the row count must equal the declared count. Each load is recorded in
`raw._load_log` with the file hash, so every raw row links back to its source file.
"""

from __future__ import annotations

import csv
import hashlib
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg
import yaml
from psycopg import sql

from tools.config import ROOT, Config, load_config, path_of, warehouse_dsn

CHUNK = 1 << 20


@dataclass(frozen=True)
class LoadResult:
    table: str
    rows: int
    sha256: str


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(CHUNK):
            h.update(block)
    return h.hexdigest()


def read_header(path: Path) -> list[str]:
    """First CSV record of the file, with a leading UTF-8 BOM removed (header only; data is untouched)."""
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return next(csv.reader(f))


def split_table(name: str) -> tuple[str, str]:
    schema, _, table = name.partition(".")
    if not schema or not table:
        raise ValueError(f"table name must be schema.table: {name}")
    return schema, table


def check_file(entry: dict[str, Any], path: Path) -> str:
    """Raise ValueError unless the file matches the spec's hash and header. Returns the hash."""
    digest = file_sha256(path)
    if digest != entry["sha256"]:
        raise ValueError(f"{path.name}: sha256 {digest} != spec {entry['sha256']} (raw file changed?)")
    header = read_header(path)
    if header != entry["columns"]:
        raise ValueError(f"{path.name}: header {header} != declared columns {entry['columns']}")
    return digest


def load_file(
    conn: psycopg.Connection[Any], entry: dict[str, Any], path: Path, commit: str | None
) -> LoadResult:
    digest = check_file(entry, path)
    schema, table = split_table(entry["table"])
    ident = sql.Identifier(schema, table)
    cols = sql.SQL(", ").join(sql.Identifier(c) for c in entry["columns"])
    defs = sql.SQL(", ").join(sql.SQL("{} text").format(sql.Identifier(c)) for c in entry["columns"])
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(sql.SQL("create schema if not exists {}").format(sql.Identifier(schema)))
        cur.execute(sql.SQL("drop table if exists {}").format(ident))
        cur.execute(sql.SQL("create table {} ({})").format(ident, defs))
        copy_sql = sql.SQL("copy {} ({}) from stdin with (format csv, header true, encoding 'UTF8')")
        with cur.copy(copy_sql.format(ident, cols)) as copy, path.open("rb") as f:
            while block := f.read(CHUNK):
                copy.write(block)
        cur.execute(sql.SQL("select count(*) from {}").format(ident))
        row = cur.fetchone()
        rows = int(row[0]) if row else -1
        if rows != entry["rows"]:
            raise ValueError(f"{entry['table']}: loaded {rows} rows, spec declares {entry['rows']}")
        cur.execute(
            "insert into raw._load_log (table_name, source_file, sha256, rows, loader_commit) "
            "values (%s, %s, %s, %s, %s)",
            (entry["table"], path.name, digest, rows, commit),
        )
    return LoadResult(entry["table"], rows, digest)


def ensure_load_log(conn: psycopg.Connection[Any]) -> None:
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("create schema if not exists raw")
        cur.execute(
            "create table if not exists raw._load_log ("
            " load_id bigint generated always as identity primary key,"
            " table_name text not null, source_file text not null, sha256 text not null,"
            " rows bigint not null, loader_commit text, loaded_at timestamptz not null default now())"
        )


def git_commit() -> str | None:
    r = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT, check=False)
    return r.stdout.strip() or None


def load_all(cfg: Config) -> list[LoadResult]:
    sources = yaml.safe_load((path_of(cfg, "spec_dir") / "sources.yaml").read_text(encoding="utf-8"))
    raw_dir = ROOT / sources["raw_dir"]
    commit = git_commit()
    with psycopg.connect(warehouse_dsn(cfg)) as conn:
        ensure_load_log(conn)
        return [load_file(conn, e, raw_dir / e["name"], commit) for e in sources["files"]]


def main() -> int:
    try:
        results = load_all(load_config())
    except (ValueError, psycopg.Error) as exc:
        print(f"FAIL raw load: {exc}")
        return 1
    for r in results:
        print(f"ok   {r.table}: {r.rows} rows, sha256 {r.sha256[:12]}")
    print("PASS raw load")
    return 0


if __name__ == "__main__":
    sys.exit(main())
