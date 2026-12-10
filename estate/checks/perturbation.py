"""DQ8 truth verification by perturbation (DATA.md §4).

For every raw or PII source column that the truth manifest uses, and in two modes:
  shift: change the value on about a quarter of the rows (number +7, timestamp +3 days 5 hours,
         category -> the next allowed value, other text -> suffix "~p");
  null:  set about an eighth of the rows (a different subset) to NULL; skipped for primary-key columns.
In one transaction per (column, mode): perturb, rebuild every derived table from the SQL that really builds
it (dbt's compiled models, then the task SQL in estate/sql and estate.tasks), hash every output column, then
ROLL BACK. Nothing persists, so a failed run cannot leave the warehouse perturbed.

A column is an observed dependent iff its hash differs from an unperturbed rebuild. Against the manifest:
  missing edge:   a column changed that the manifest cannot reach from the source (value or indirect edges);
  false edge:     a column reachable through value edges alone changed in neither mode.
If a perturbation makes a build fail (e.g. a NULL key violates a primary key), every column of that table counts
as changed and the table keeps its previous content for downstream builds.
Either blocks the build. Columns with no inputs (run timestamps, literals) are not compared.
A categorical column (allowed_values) is shifted once per rotation offset 1..n-1, so every value is mapped
to every other value at least once (a single rotation never turned 'delivered' into 'canceled', so a real
dependency through counts_for_gmv stayed invisible; found 2026-12-11).
"""

from __future__ import annotations

import json
import subprocess
import time
from collections import defaultdict, deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import psycopg
import yaml
from psycopg import sql

from estate.generator.manifest import build_manifest
from estate.tasks import log_row_counts, run_statements
from tools.config import ROOT, Config, path_of

DBT_DIR = ROOT / "estate" / "dbt"
FIXED_TS = datetime(2000, 1, 1, tzinfo=UTC)
NUMERIC = r"^-?[0-9]+(\.[0-9]+)?$"
TIMESTAMP = r"^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}$"
TIMEOUTS = "set local statement_timeout = '300s'; set local lock_timeout = '30s'"


@dataclass
class Builder:
    name: str
    deps: set[str]
    run: Callable[[psycopg.Connection[Any]], None]


@dataclass
class Outcome:
    source: str
    observed: set[str] = field(default_factory=set)
    by_mode: dict[str, list[str]] = field(default_factory=dict)
    missing_edges: list[str] = field(default_factory=list)
    false_edges: list[str] = field(default_factory=list)
    seconds: float = 0.0


# --------------------------------------------------------------------------- builders


def dbt_executable() -> str:
    exe = ROOT / ".venvs" / "dbt" / "Scripts" / "dbt.exe"
    return str(exe if exe.exists() else ROOT / ".venvs" / "dbt" / "bin" / "dbt")


def compile_dbt() -> dict[str, Any]:
    r = subprocess.run(
        [dbt_executable(), "compile", "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR), "--quiet"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )
    if r.returncode:
        raise RuntimeError(f"dbt compile failed: {(r.stdout + r.stderr)[-1500:]}")
    manifest: dict[str, Any] = json.loads((DBT_DIR / "target" / "manifest.json").read_text(encoding="utf-8"))
    return manifest


def recreate(name: str, code: str) -> Callable[[psycopg.Connection[Any]], None]:
    schema, _, table = name.partition(".")

    def run(conn: psycopg.Connection[Any]) -> None:
        kind = conn.execute(
            b"select c.relkind from pg_class c join pg_namespace n on n.oid = c.relnamespace"
            b" where n.nspname = %s and c.relname = %s",
            (schema, table),
        ).fetchone()
        ident = sql.Identifier(schema, table)
        if kind and kind[0] == "v":
            conn.execute(sql.SQL("drop view {} cascade").format(ident))
        elif kind:
            conn.execute(sql.SQL("drop table {} cascade").format(ident))
        conn.execute(sql.SQL("create table {} as ").format(ident) + sql.SQL(code))

    return run


def rebuild_row_counts(conn: psycopg.Connection[Any]) -> None:
    conn.execute(b"create schema if not exists ops")
    conn.execute(b"drop table if exists ops.row_count_log")
    log_row_counts(conn, FIXED_TS)


def builders(dbt_manifest: dict[str, Any]) -> list[Builder]:
    """Every derived table with the code that builds it, in dependency order."""
    out: dict[str, Builder] = {}
    names = {}
    for uid, node in dbt_manifest["nodes"].items():
        if node["resource_type"] == "model":
            names[uid] = f"{node['schema']}.{node['alias']}"
    for uid, src in dbt_manifest["sources"].items():
        names[uid] = f"{src['schema']}.{src['name']}"
    for uid, node in dbt_manifest["nodes"].items():
        if node["resource_type"] != "model":
            continue
        name = names[uid]
        out[name] = Builder(name, {names[d] for d in node["depends_on"]["nodes"]}, recreate(name, node["compiled_code"]))
    out["mart.category_daily"] = Builder(
        "mart.category_daily",
        {"mart.fct_order_items", "mart.fct_orders"},
        lambda c: (run_statements(c, "merge_category_daily"), None)[1],
    )
    out["mart.kpi_snapshot"] = Builder(
        "mart.kpi_snapshot", {"mart.monthly_kpis"}, lambda c: (run_statements(c, "snapshot_kpis"), None)[1]
    )
    out["ops.row_count_log"] = Builder("ops.row_count_log", {"mart.monthly_kpis"}, rebuild_row_counts)
    return topo_sort(out)


def topo_sort(nodes: dict[str, Builder]) -> list[Builder]:
    indeg = {n: sum(1 for d in b.deps if d in nodes) for n, b in nodes.items()}
    users: dict[str, list[str]] = defaultdict(list)
    for n, b in nodes.items():
        for d in b.deps:
            if d in nodes:
                users[d].append(n)
    ready = deque(sorted(n for n, k in indeg.items() if k == 0))
    order: list[Builder] = []
    while ready:
        n = ready.popleft()
        order.append(nodes[n])
        for u in sorted(users[n]):
            indeg[u] -= 1
            if indeg[u] == 0:
                ready.append(u)
    if len(order) != len(nodes):
        raise RuntimeError("cycle among derived tables")
    return order


# --------------------------------------------------------------------------- hashing


def column_hashes(conn: psycopg.Connection[Any], datasets: Iterable[dict[str, Any]]) -> dict[str, str]:
    """md5 of each column's values as a multiset (sorted by value, byte order). Row order and which row a value
    sits on are not part of a column's value: perturbing a key reorders rows without changing sibling columns
    (the first sweep reported ~45 such false "missing edges", 2026-12-11). Regrouping still changes the
    multiset of an aggregated or windowed column, which is how group_by dependencies show up."""
    out: dict[str, str] = {}
    for d in datasets:
        parts = []
        for c in d["columns"]:
            ident = sql.Identifier(c["name"])
            parts.append(
                sql.SQL(
                    "md5(string_agg(coalesce({c}::text, '<null>'), '|' order by {c}::text collate \"C\" nulls first))"
                ).format(c=ident)
            )
        schema, _, table = d["name"].partition(".")
        q = sql.SQL("select {} from {}").format(sql.SQL(", ").join(parts), sql.Identifier(schema, table))
        row = conn.execute(q).fetchone()
        assert row is not None
        for c, h in zip(d["columns"], row, strict=True):
            out[f"{d['name']}.{c['name']}"] = h or "<empty>"
    return out


# --------------------------------------------------------------------------- perturbation


def modes(allowed: list[str] | None) -> list[str]:
    return [f"shift{k}" for k in range(1, len(allowed))] + ["null"] if allowed else ["shift1", "null"]


def perturbation_sql(
    conn: psycopg.Connection[Any], table: str, column: str, mode: str, allowed: list[str] | None
) -> sql.Composed | None:
    schema, _, name = table.partition(".")
    t, c = sql.Identifier(schema, name), sql.Identifier(column)
    if mode == "null":
        pk = conn.execute(
            b"select 1 from information_schema.key_column_usage k join information_schema.table_constraints tc"
            b" using (constraint_schema, constraint_name) where tc.constraint_type = 'PRIMARY KEY'"
            b" and k.table_schema = %s and k.table_name = %s and k.column_name = %s",
            (schema, name, column),
        ).fetchone()
        if pk:
            return None
        return sql.SQL(
            "alter table {t} alter column {c} drop not null; update {t} set {c} = null where (hashtext(ctid::text) & 7) = 1"
        ).format(t=t, c=c)
    kind = conn.execute(
        sql.SQL("select bool_and({c} ~ %s), bool_and({c} ~ %s) from {t} where {c} is not null").format(c=c, t=t),
        (NUMERIC, TIMESTAMP),
    ).fetchone()
    assert kind is not None
    offset = int(mode.removeprefix("shift"))
    if allowed:
        cases = sql.SQL(" ").join(
            sql.SQL("when {} then {}").format(sql.Literal(a), sql.Literal(allowed[(i + offset) % len(allowed)]))
            for i, a in enumerate(allowed)
        )
        new = sql.SQL("case {c} {cases} else {c} end").format(c=c, cases=cases)
    elif kind[0]:
        new = sql.SQL("({c}::numeric + 7)::text").format(c=c)
    elif kind[1]:
        new = sql.SQL("to_char({c}::timestamp + interval '3 days 5 hours', 'YYYY-MM-DD HH24:MI:SS')").format(c=c)
    else:
        new = sql.SQL("{c} || '~p'").format(c=c)
    return sql.SQL("update {t} set {c} = {new} where (hashtext(ctid::text) & 3) = 0").format(t=t, c=c, new=new)


# --------------------------------------------------------------------------- expectations


def closures(manifest: dict[str, Any]) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """Adjacency for value edges only, and for value plus indirect edges (an indirect edge reaches every
    column of its target dataset)."""
    cols_of = {d["name"]: [f"{d['name']}.{c['name']}" for c in d["columns"]] for d in manifest["datasets"]}
    value: dict[str, set[str]] = defaultdict(set)
    full: dict[str, set[str]] = defaultdict(set)
    for e in manifest["column_edges"]:
        value[e["src"]].add(e["dst"])
        full[e["src"]].add(e["dst"])
    for e in manifest["indirect_edges"]:
        full[e["src"]].update(cols_of[e["dst_dataset"]])
    return value, full


def reach(adj: dict[str, set[str]], start: str) -> set[str]:
    seen: set[str] = set()
    todo = [start]
    while todo:
        for nxt in adj.get(todo.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return seen


# --------------------------------------------------------------------------- run


def run_dq8(cfg: Config, conn: psycopg.Connection[Any], only: list[str] | None = None) -> dict[str, Any]:
    spec_dir = path_of(cfg, "spec_dir")
    manifest = build_manifest(spec_dir)
    sources = yaml.safe_load((spec_dir / "sources.yaml").read_text(encoding="utf-8"))
    pii = yaml.safe_load((spec_dir / "pii.yaml").read_text(encoding="utf-8"))
    allowed = {f"{f['table']}.{col}": vals for f in sources["files"] for col, vals in f.get("allowed_values", {}).items()}
    order = builders(compile_dbt())
    built = {b.name for b in order}
    derived = [d for d in manifest["datasets"] if d["name"] in built]
    if {d["name"] for d in manifest["datasets"] if d["layer"] not in ("raw", "pii")} != built:
        raise RuntimeError(f"manifest datasets and builders differ: {sorted(built)}")
    no_input = {
        f"{m['name']}.{c['name']}"
        for m in yaml.safe_load((spec_dir / "models.yaml").read_text(encoding="utf-8"))["models"]
        for c in m["columns"]
        if not c["inputs"]
    }
    value_adj, full_adj = closures(manifest)
    srcs = sorted(
        {e["src"] for e in manifest["column_edges"]} | {e["src"] for e in manifest["indirect_edges"]},
    )
    srcs = [s for s in srcs if s.split(".")[0] in ("raw", "pii") and (not only or s in only)]

    def rebuild_and_hash(perturb: sql.Composed | None) -> dict[str, str]:
        with conn.transaction(force_rollback=True):
            conn.execute(TIMEOUTS.encode())
            if perturb is not None:
                conn.execute(perturb)
            failed: dict[str, str] = {}
            for b in order:
                try:
                    with conn.transaction():  # savepoint: a failed build keeps the table's previous content
                        b.run(conn)
                except psycopg.Error as exc:
                    if perturb is None:
                        raise
                    failed[b.name] = type(exc).__name__
            hashes = {k: v for k, v in column_hashes(conn, derived).items() if k not in no_input}
            for name, err in failed.items():  # the perturbation broke this build: every column counts as changed
                for k in hashes:
                    if k.startswith(name + "."):
                        hashes[k] = f"<build failed: {err}>"
            return hashes

    t0 = time.perf_counter()
    baseline = rebuild_and_hash(None)
    if rebuild_and_hash(None) != baseline:
        raise RuntimeError("two unperturbed rebuilds differ: the build is not deterministic")
    outcomes: list[Outcome] = []
    for s in srcs:
        o = Outcome(s)
        t1 = time.perf_counter()
        table, _, column = s.rpartition(".")
        for mode in modes(allowed.get(s)):
            stmt = perturbation_sql(conn, table, column, mode, allowed.get(s))
            if stmt is None:
                o.by_mode[mode] = ["skipped: primary key"]
                continue
            changed = {k for k, v in rebuild_and_hash(stmt).items() if baseline[k] != v}
            o.by_mode[mode] = sorted(changed)
            o.observed |= changed
        # pii.* is not rebuilt here (injection is verified by DQ2 and DQ11), so it is not an expectation.
        reach_value = {c for c in reach(value_adj, s) - no_input if not c.startswith("pii.")}
        reach_full = {c for c in reach(full_adj, s) - no_input if not c.startswith("pii.")}
        o.missing_edges = sorted(o.observed - reach_full)
        o.false_edges = sorted(reach_value - o.observed)
        o.seconds = round(time.perf_counter() - t1, 2)
        outcomes.append(o)
    sample_problems = [
        f"perturbation_sample {p['source']}: expected {d} to change"
        for p in pii["perturbation_sample"]
        for o in outcomes
        if o.source == p["source"]
        for d in p["expected_downstream"]
        if d not in o.observed
    ]
    return {
        "outcomes": outcomes,
        "sample_problems": sample_problems,
        "baseline_columns": len(baseline),
        "seconds": round(time.perf_counter() - t0, 2),
    }
