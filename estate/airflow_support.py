"""Task bodies for the Estate's Airflow Dags (M1 slice 5, ADR-018). The Dags in airflow/dags stay thin and call
these, and these reuse the code `make estate` runs, so both paths write identical data (DQ11 checks PII).

Airflow imports happen inside functions: this module is importable (and testable) without Airflow.
Paths are the container's: the repo is mounted at /opt/tributary, raw Olist files are also mounted read-only
into the warehouse container at /srv/raw/olist for server-side COPY.
"""

from __future__ import annotations

import csv
import json
import shlex
from pathlib import Path
from typing import Any

import yaml

from tools.config import ROOT

SPEC = ROOT / "estate" / "spec"
WAREHOUSE_RAW_DIR = "/srv/raw/olist"
OUT_DIR = Path("/opt/tributary/datasets/out")
CONN_ID = "estate"


def sources() -> dict[str, Any]:
    spec: dict[str, Any] = yaml.safe_load((SPEC / "sources.yaml").read_text(encoding="utf-8"))
    return spec


def qident(name: str) -> str:
    """Quote a dotted identifier from the spec. Spec names are plain lower-case identifiers (checked)."""
    parts = name.split(".")
    for p in parts:
        if not p.replace("_", "").isalnum() or p != p.lower():
            raise ValueError(f"unexpected identifier {name!r}")
    return ".".join(f'"{p}"' for p in parts)


def qliteral(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


# --------------------------------------------------------------------------- estate_ingest


def checksum_command(raw_dir: str = "/opt/tributary/raw/olist") -> str:
    """Bash: verify every raw file against the sha256 in sources.yaml (sha256sum -c fails on any mismatch)."""
    lines = "\\n".join(f"{f['sha256']}  {f['name']}" for f in sources()["files"])
    return f"cd {shlex.quote(raw_dir)} && printf '{lines}\\n' | sha256sum -c -"


def create_raw_statements() -> list[str]:
    out = ["create schema if not exists raw"]
    for f in sources()["files"]:
        cols = ", ".join(f'"{c}" text' for c in f["columns"])
        out += [f"drop table if exists {qident(f['table'])} cascade", f"create table {qident(f['table'])} ({cols})"]
    out.append(
        "create table if not exists raw._load_log (load_id bigint generated always as identity primary key,"
        " table_name text not null, source_file text not null, sha256 text not null, rows bigint not null,"
        " loader_commit text, loaded_at timestamptz not null default now())"
    )
    return out


def copy_raw_statements() -> list[str]:
    """Server-side COPY of the unmodified files (same CSV semantics as estate.load.raw), a row-count assertion per
    table, and a load-log row. The sha256 was verified by verify_checksums before this task runs."""
    out = []
    for f in sources()["files"]:
        t = qident(f["table"])
        cols = ", ".join(f'"{c}"' for c in f["columns"])
        path = qliteral(f"{WAREHOUSE_RAW_DIR}/{f['name']}")
        out.append(f"copy {t} ({cols}) from {path} with (format csv, header true, encoding 'UTF8')")
        out.append(
            f"do $$ begin if (select count(*) from {t}) <> {int(f['rows'])} then"
            f" raise exception 'row count mismatch in %', {qliteral(f['table'])}; end if; end $$"
        )
        out.append(
            "insert into raw._load_log (table_name, source_file, sha256, rows, loader_commit) values"
            f" ({qliteral(f['table'])}, {qliteral(f['name'])}, {qliteral(f['sha256'])}, {int(f['rows'])}, 'airflow')"
        )
    return out


# --------------------------------------------------------------------------- estate_pii_injection


def pii_table(name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    spec = yaml.safe_load((SPEC / "pii.yaml").read_text(encoding="utf-8"))
    table = next(t for t in spec["tables"] if t["name"] == name)
    return table, spec["generator"]


def inject_with_sqlalchemy(dsn_url: str) -> int:
    """inject_customers: a deliberate black box. Reads and writes through SQLAlchemy and psycopg directly, not
    through an Airflow hook, so no lineage should be reported (python-black-box)."""
    from sqlalchemy import create_engine

    from estate.pii.generate import generate_table
    from estate.pii.inject import source_ids, write_table

    table, gen = pii_table("pii.customer_contacts")
    engine = create_engine(dsn_url)
    try:
        raw = engine.raw_connection()
        try:
            conn = raw.driver_connection  # psycopg 3 connection
            rows = generate_table(table, source_ids(conn, table), gen)  # type: ignore[arg-type]
            write_table(conn, table, rows, gen, written_by="airflow-sqlalchemy")  # type: ignore[arg-type]
            conn.commit()  # type: ignore[union-attr]
        finally:
            raw.close()
    finally:
        engine.dispose()
    return len(rows)


def inject_with_hook() -> int:
    """inject_sellers: the same job through PostgresHook (run + insert_rows), to measure hook-level lineage."""
    from airflow.providers.postgres.hooks.postgres import PostgresHook

    from estate.pii.generate import generate_table, rows_sha256

    table, gen = pii_table("pii.seller_contacts")
    hook = PostgresHook(postgres_conn_id=CONN_ID)
    src_table, _, src_col = table["source_keys"].rpartition(".")
    ids = [r[0] for r in hook.get_records(f'select "{src_col}" from {qident(src_table)} order by 1')]
    rows = generate_table(table, ids, gen)
    cols = [table["key"]] + [c["name"] for c in table["columns"]]
    target = qident(table["name"])
    defs = ", ".join(f'"{c}" text not null' for c in cols)
    hook.run(
        [
            "create schema if not exists pii",
            "create table if not exists pii._injection_log (injection_id bigint generated always as identity primary key,"
            " table_name text not null, rows bigint not null, content_sha256 text not null, faker_version text not null,"
            " locale text not null, seed bigint not null, written_by text not null,"
            " injected_at timestamptz not null default now())",
            f'create table if not exists {target} ({defs}, primary key ("{cols[0]}"))',
        ]
    )
    # Not one transaction: hook.run and insert_rows commit separately, so the table is briefly empty. Harmless
    # here, because dbt only runs after this task succeeds (asset schedule).
    hook.run(f"truncate {target}")
    hook.insert_rows(table["name"], [[r[c] for c in cols] for r in rows], target_fields=cols, commit_every=5000)
    hook.run(
        "insert into pii._injection_log (table_name, rows, content_sha256, faker_version, locale, seed, written_by)"
        " values (%s, %s, %s, %s, %s, %s, %s)",
        parameters=(
            table["name"],
            len(rows),
            rows_sha256(rows, cols),
            gen["version"],
            gen["locale"],
            gen["seed"],
            "airflow-hook",
        ),
    )
    return len(rows)


# --------------------------------------------------------------------------- estate_category_merge


def log_row_counts_with_hook() -> int:
    """log_row_counts: count computed in Python, bound into INSERT ... VALUES (%s, %s, %s) (parameterized-insert)."""
    from datetime import UTC, datetime

    from airflow.providers.postgres.hooks.postgres import PostgresHook

    from estate.tasks import ROW_COUNT_TABLE

    hook = PostgresHook(postgres_conn_id=CONN_ID)
    first = hook.get_first("select count(*) from mart.monthly_kpis")
    n = int(first[0])
    hook.run(
        [
            "create schema if not exists ops",
            "create table if not exists ops.row_count_log (logged_ts timestamptz not null, table_name text not null,"
            " row_count bigint not null, primary key (logged_ts, table_name))",
        ]
    )
    hook.run(
        "insert into ops.row_count_log (logged_ts, table_name, row_count) values (%s, %s, %s)",
        parameters=(datetime.now(UTC), ROW_COUNT_TABLE, n),
    )
    return n


# --------------------------------------------------------------------------- estate_state_reports


def list_states(dsn: str) -> list[str]:
    import psycopg

    with psycopg.connect(dsn) as conn:
        return [r[0] for r in conn.execute("select distinct seller_state from mart.seller_performance order by 1")]


def write_state_report(dsn: str, state: str, out_dir: Path = OUT_DIR) -> str:
    import psycopg

    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"state_report_{state}.csv"
    with psycopg.connect(dsn) as conn:
        rows = conn.execute(
            "select seller_id, items_sold, gmv, avg_review_score, late_delivery_rate, state_gmv_rank"
            " from mart.seller_performance where seller_state = %s order by state_gmv_rank, seller_id",
            (state,),
        ).fetchall()
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["seller_id", "items_sold", "gmv", "avg_review_score", "late_delivery_rate", "state_gmv_rank"])
        w.writerows(rows)
    return str(path)


def write_state_manifest(dsn: str, out_dir: Path = OUT_DIR) -> str:
    import psycopg

    out_dir.mkdir(parents=True, exist_ok=True)
    with psycopg.connect(dsn) as conn:
        rows = conn.execute(
            "select seller_state, count(*), sum(gmv) from mart.seller_performance group by 1 order by 1"
        ).fetchall()
    path = out_dir / "state_manifest.json"
    body = [{"state": s, "sellers": n, "gmv": str(g) if g is not None else None} for s, n, g in rows]
    path.write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8")
    return str(path)


# --------------------------------------------------------------------------- review approval and LLM task


def draft_kpi_summary(dsn: str, out_dir: Path = OUT_DIR) -> str:
    import psycopg

    out_dir.mkdir(parents=True, exist_ok=True)
    with psycopg.connect(dsn) as conn:
        rows = conn.execute("select month, gmv, orders, late_delivery_rate from mart.monthly_kpis order by month").fetchall()
    lines = ["# KPI summary (draft)", "", "| month | gmv | orders | late rate |", "|---|---|---|---|"]
    lines += [f"| {m:%Y-%m} | {g} | {o} | {r} |" for m, g, o, r in rows]
    path = out_dir / "kpi_summary_draft.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(path)


def describe_columns(dsn: str, out_dir: Path = OUT_DIR) -> str:
    """LLM task (ADR-015). Until M3 chooses a model this is the stub backend: fixed text, labelled as such, and no
    network call, whether or not GROQ_API_KEY is set."""
    import psycopg

    out_dir.mkdir(parents=True, exist_ok=True)
    with psycopg.connect(dsn) as conn:
        cols = conn.execute(
            "select table_schema || '.' || table_name || '.' || column_name from information_schema.columns"
            " where (table_schema, table_name) in (('mart', 'fct_orders'), ('mart', 'seller_performance'))"
            " order by table_name, ordinal_position"
        ).fetchall()
    body = {"backend": "stub", "model": None, "descriptions": {c: "stub description (no model until M3)" for (c,) in cols}}
    path = out_dir / "column_descriptions.json"
    path.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return str(path)
