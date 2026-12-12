"""`make data-audit`: the data quality gates of DATA.md §4. Failures block; they never just warn.

    python -m estate.checks.data_audit                 # every gate; exit 1 while any fails or is not built
    python -m estate.checks.data_audit --gates DQ1,DQ2 # a subset, for development

Built so far: DQ1 to DQ6 on the raw Olist layer and the synthetic PII tables, DQ7 on the truth manifest,
DQ11 on the manifest, PII, question bank, and staging and marts (built twice in a scratch database).
DQ8 by perturbation over dbt and task SQL (slice 4).
DQ9 and DQ10 live in estate/checks/harness_gates.py; DQ10 and DQ12 need human review to pass.
Every run writes a JSON report to <results_dir>/data-audit/ with the commit, spec hash and data version.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import yaml
from psycopg import sql

from estate.checks import derived_quality
from estate.checks.annotation import dq12_problems
from estate.checks.build_determinism import check as build_check
from estate.checks.determinism import COVERS, PENDING, fingerprint_in_subprocess
from estate.checks.harness_gates import dq9_problems, dq10_problems
from estate.checks.manifest_validity import validate_manifest
from estate.checks.perturbation import run_dq8
from estate.generator.manifest import build_manifest, spec_sha256
from estate.load.raw import file_sha256
from estate.pii.generate import check_faker_version, rows_sha256
from tools.config import ROOT, Config, load_config, path_of, warehouse_dsn
from tools.config import git_state as config_git_state

ALL_GATES = ("DQ1", "DQ2", "DQ3", "DQ4", "DQ5", "DQ6", "DQ7", "DQ8", "DQ9", "DQ10", "DQ11", "DQ12")
CARD_FIELDS = (
    "Source URL",
    "License / terms",
    "Retrieved on",
    "Version / commit",
    "sha256 of raw files",
    "Tier",
    "Schema",
    "Row counts",
    "Null-rate bounds",
    "Known biases and gaps",
    "Allowed uses",
    "Forbidden uses",
)


@dataclass
class GateResult:
    gate: str
    status: str  # pass | fail | not-built
    problems: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    seconds: float | None = None


@dataclass
class Context:
    cfg: Config
    sources: dict[str, Any]
    pii: dict[str, Any]
    conn: psycopg.Connection[Any] | None

    def query(self, q: sql.SQL | sql.Composed | str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
        assert self.conn is not None, "this gate needs the warehouse"
        with self.conn.cursor() as cur:
            cur.execute(q, params)
            return cur.fetchall()

    def scalar(self, q: sql.SQL | sql.Composed | str, params: tuple[Any, ...] = ()) -> Any:
        return self.query(q, params)[0][0]


def ident(table: str) -> sql.Identifier:
    schema, _, name = table.partition(".")
    return sql.Identifier(schema, name)


def col(name: str) -> sql.Identifier:
    return sql.Identifier(name)


# --------------------------------------------------------------------------- DQ1 provenance


def card_problems(text: str, name: str) -> list[str]:
    problems = []
    lines = {ln.strip() for ln in text.splitlines() if ln.strip().startswith("- ")}
    for key in CARD_FIELDS:
        hit = [ln for ln in lines if ln[2:].startswith(key)]
        if not hit:
            problems.append(f"{name}: field '{key}' missing")
        elif "PENDING" in hit[0]:
            problems.append(f"{name}: field '{key}' is PENDING")
    return problems


def dq1(ctx: Context) -> GateResult:
    r = GateResult("DQ1", "pass")
    for card in ctx.cfg["audit"]["cards"]:
        path = ROOT / card
        if not path.exists():
            r.problems.append(f"data card {card} does not exist")
            continue
        r.problems += card_problems(path.read_text(encoding="utf-8"), card)
    olist_card = (ROOT / ctx.sources["data_card"]).read_text(encoding="utf-8")
    raw_dir = ROOT / ctx.sources["raw_dir"]
    for f in ctx.sources["files"]:
        path = raw_dir / f["name"]
        if not path.exists():
            r.problems.append(f"raw file {path} missing")
            continue
        if file_sha256(path) != f["sha256"]:
            r.problems.append(f"{f['name']}: sha256 on disk differs from sources.yaml")
        if f["sha256"] not in olist_card:
            r.problems.append(f"{f['name']}: sha256 in sources.yaml is not in the data card")
    r.metrics["files_hashed"] = len(ctx.sources["files"])
    return r


def add_derived(ctx: Context, r: GateResult) -> None:
    """The same gate on the staging and mart tables, from estate/checks/derived.yaml (read only)."""
    assert ctx.conn is not None, "this gate needs the warehouse"
    problems, metrics = derived_quality.gate(ctx.conn, path_of(ctx.cfg, "spec_dir"), r.gate)
    r.problems += problems
    r.metrics["derived"] = metrics


# --------------------------------------------------------------------------- DQ2 schema + lossless load


def source_records(path: Path) -> Iterator[list[str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        next(reader)
        yield from reader


MOD = 1 << 256


def record_hash(values: tuple[Any, ...]) -> int:
    text = json.dumps(list(values), ensure_ascii=False, separators=(",", ":"))
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest(), "big")


def dq2(ctx: Context) -> GateResult:
    r = GateResult("DQ2", "pass")
    raw_dir = ROOT / ctx.sources["raw_dir"]
    for f in ctx.sources["files"]:
        schema, _, table = f["table"].partition(".")
        cols = ctx.query(
            "select column_name, data_type from information_schema.columns "
            "where table_schema = %s and table_name = %s order by ordinal_position",
            (schema, table),
        )
        if [c for c, _ in cols] != f["columns"]:
            r.problems.append(f"{f['table']}: columns {[c for c, _ in cols]} != declared {f['columns']}")
            continue
        if any(t != "text" for _, t in cols):
            r.problems.append(f"{f['table']}: raw columns must all be text, got {sorted({t for _, t in cols})}")
        logged = ctx.query(
            "select sha256 from raw._load_log where table_name = %s order by load_id desc limit 1",
            (f["table"],),
        )
        if not logged or logged[0][0] != f["sha256"]:
            r.problems.append(f"{f['table']}: last load log entry does not carry the spec sha256")
        # Lossless check: the warehouse holds exactly the source records, as a multiset. Unquoted empty ->
        # NULL (the files have no quoted empty fields; measured 2026-12-11). Physical order is not part of
        # the data (an UPDATE can move a row), so the verdict uses an order-independent hash: the sum of
        # per-record sha256 values mod 2**256, plus the count. A record-by-record walk in ctid order runs
        # alongside and only supplies example differences when the multisets disagree.
        assert ctx.conn is not None
        src_sum = db_sum = src_n = db_n = 0
        examples: list[str] = []
        with ctx.conn.cursor(name=f"dq2_{table}") as cur:
            cur.itersize = 50_000
            cur.execute(sql.SQL("select * from {} order by ctid").format(ident(f["table"])))
            db_rows = iter(cur)
            for src in source_records(raw_dir / f["name"]):
                expected = tuple(v if v != "" else None for v in src)
                src_sum, src_n = (src_sum + record_hash(expected)) % MOD, src_n + 1
                db = next(db_rows, None)
                if db is not None:
                    db_sum, db_n = (db_sum + record_hash(tuple(db))) % MOD, db_n + 1
                if db != expected and len(examples) < 3:
                    examples.append(f"{f['table']} record {src_n}: db {db!r} vs source {expected!r}")
            for db in db_rows:
                db_sum, db_n = (db_sum + record_hash(tuple(db))) % MOD, db_n + 1
        lossless = src_sum == db_sum and src_n == db_n
        if not lossless:
            r.problems.append(f"{f['table']}: warehouse records differ from the source file ({db_n} vs {src_n} records)")
            r.problems += examples
        r.metrics[f["table"]] = {"records": src_n, "lossless": lossless, "same_physical_order": not examples}
    pii_checks(ctx, r)
    return r


# --------------------------------------------------------------------------- DQ3 completeness


def dq3(ctx: Context) -> GateResult:
    r = GateResult("DQ3", "pass")
    for f in ctx.sources["files"]:
        bounds = f.get("null_bounds") or {}
        parts = sql.SQL(", ").join(
            sql.SQL("count(*) - count({c}), count(*) filter (where {c} = '')").format(c=col(c)) for c in f["columns"]
        )
        row = ctx.query(sql.SQL("select count(*), {} from {}").format(parts, ident(f["table"])))[0]
        total, rest = row[0], row[1:]
        stats = {}
        for i, c in enumerate(f["columns"]):
            nulls, empties = rest[2 * i], rest[2 * i + 1]
            rate = nulls / total if total else 0.0
            stats[c] = {"nulls": nulls, "rate": round(rate, 6), "empty_strings": empties}
            bound = bounds.get(c, 0.0)
            if rate > bound:
                r.problems.append(f"{f['table']}.{c}: null rate {rate:.4f} > bound {bound}")
            if empties:
                r.problems.append(f"{f['table']}.{c}: {empties} empty strings (quoted empty fields were not expected)")
        r.metrics[f["table"]] = stats
    pii_checks(ctx, r)
    add_derived(ctx, r)
    return r


# --------------------------------------------------------------------------- DQ4 uniqueness


def dq4(ctx: Context) -> GateResult:
    r = GateResult("DQ4", "pass")
    for f in ctx.sources["files"]:
        pk = f.get("primary_key")
        if not pk:
            r.metrics[f["table"]] = "no declared key"
            continue
        cols = sql.SQL(", ").join(col(c) for c in pk)
        not_null = sql.SQL(" or ").join(sql.SQL("{} is null").format(col(c)) for c in pk)
        dupes = ctx.scalar(
            sql.SQL("select count(*) from (select {c} from {t} group by {c} having count(*) > 1) d").format(
                c=cols, t=ident(f["table"])
            )
        )
        nulls = ctx.scalar(sql.SQL("select count(*) from {} where {}").format(ident(f["table"]), not_null))
        r.metrics[f["table"]] = {"key": pk, "duplicate_groups": dupes, "null_keys": nulls}
        if dupes or nulls:
            r.problems.append(f"{f['table']} key {pk}: {dupes} duplicate groups, {nulls} null keys")
    pii_checks(ctx, r)
    add_derived(ctx, r)
    return r


# --------------------------------------------------------------------------- DQ5 referential integrity


def dq5(ctx: Context) -> GateResult:
    r = GateResult("DQ5", "pass")
    for fk in ctx.sources["foreign_keys"]:
        ct, _, cc = fk["child"].rpartition(".")
        pt, _, pc = fk["parent"].rpartition(".")
        orphans, nulls, total = ctx.query(
            # One anti-join against the distinct parent keys (hash join). A correlated NOT EXISTS inside
            # FILTER ran per row on these unindexed tables and took over ten minutes (2026-12-11).
            sql.SQL(
                "select count(*) filter (where c.{cc} is not null and p.k is null),"
                " count(*) filter (where c.{cc} is null), count(*)"
                " from {ct} c left join (select distinct {pc} as k from {pt}) p on p.k = c.{cc}"
            ).format(cc=col(cc), pc=col(pc), pt=ident(pt), ct=ident(ct))
        )[0]
        key = f"{fk['child']} -> {fk['parent']}"
        r.metrics[key] = {
            "orphans": orphans,
            "null_children": nulls,
            "rows": total,
            "orphan_rate": round(orphans / total, 6),
        }
        if orphans > fk["orphans"]:
            r.problems.append(f"{key}: {orphans} orphans > declared {fk['orphans']}")
        if nulls > fk.get("null_children", 0):
            r.problems.append(f"{key}: {nulls} null children > declared {fk.get('null_children', 0)}")
    pii_checks(ctx, r)
    add_derived(ctx, r)
    return r


# --------------------------------------------------------------------------- DQ6 distribution sanity


CASTS = {"numeric": "numeric", "timestamp": "timestamp", "date": "timestamp"}


def dq6(ctx: Context) -> GateResult:
    r = GateResult("DQ6", "pass")
    for f in ctx.sources["files"]:
        t = ident(f["table"])
        rows = ctx.scalar(sql.SQL("select count(*) from {}").format(t))
        m: dict[str, Any] = {"rows": rows}
        if rows != f["rows"]:
            r.problems.append(f"{f['table']}: {rows} rows != declared {f['rows']}")
        for rg in f.get("ranges", []):
            cast = sql.SQL(CASTS[rg["kind"]])
            expr = sql.SQL("cast({} as {})").format(col(rg["column"]), cast)
            if rg["kind"] == "date":
                expr = sql.SQL("cast({} as date)").format(expr)
            lo, hi = ctx.query(sql.SQL("select min({e}), max({e}) from {t}").format(e=expr, t=t))[0]
            want_lo, want_hi = parse_bound(rg["kind"], rg["min"]), parse_bound(rg["kind"], rg["max"])
            m[rg["column"]] = {"min": str(lo), "max": str(hi)}
            if lo is None or lo < want_lo or hi > want_hi:
                r.problems.append(f"{f['table']}.{rg['column']}: span {lo}..{hi} outside {rg['min']}..{rg['max']}")
        for c, allowed in (f.get("allowed_values") or {}).items():
            seen = [v for (v,) in ctx.query(sql.SQL("select distinct {c} from {t} order by 1").format(c=col(c), t=t))]
            extra = [v for v in seen if v not in allowed]
            m[c] = {"distinct": len(seen)}
            if extra:
                r.problems.append(f"{f['table']}.{c}: values not allowed by the spec: {extra}")
        r.metrics[f["table"]] = m
    pii_checks(ctx, r)
    add_derived(ctx, r)
    return r


def parse_bound(kind: str, text: str) -> Any:
    if kind == "numeric":
        return Decimal(text)
    if kind == "timestamp":
        return dt.datetime.fromisoformat(text)
    return dt.date.fromisoformat(text)


# --------------------------------------------------------------------------- synthetic PII tables (DQ2-DQ6)


def pii_checks(ctx: Context, r: GateResult) -> None:
    """The `pii.*` tables, per gate: schema and logged hash (DQ2), no nulls or empty values (DQ3), unique key
    and `unique: true` columns (DQ4), key coverage both ways against the source ids (DQ5), row counts (DQ6)."""
    for t in ctx.pii["tables"]:
        name, key = t["name"], t["key"]
        cols = [key] + [c["name"] for c in t["columns"]]
        schema, _, table = name.partition(".")
        src_table, _, src_col = t["source_keys"].rpartition(".")
        where = f"{r.gate} {name}"
        if r.gate == "DQ2":
            got = ctx.query(
                "select column_name, data_type, is_nullable from information_schema.columns "
                "where table_schema = %s and table_name = %s order by ordinal_position",
                (schema, table),
            )
            if [g[0] for g in got] != cols:
                r.problems.append(f"{where}: columns {[g[0] for g in got]} != spec {cols}")
                continue
            if any(g[1] != "text" or g[2] != "NO" for g in got):
                r.problems.append(f"{where}: every column must be text not null")
            logged = ctx.query(
                "select content_sha256 from pii._injection_log where table_name = %s order by injection_id desc limit 1",
                (name,),
            )
            actual = warehouse_rows_sha256(ctx, name, cols)
            if not logged or logged[0][0] != actual:
                r.problems.append(f"{where}: table content does not match its last injection log entry")
            r.metrics[name] = {"content_sha256": actual}
        elif r.gate == "DQ3":
            parts = sql.SQL(", ").join(
                sql.SQL("count(*) filter (where {c} is null or {c} = '')").format(c=col(c)) for c in cols
            )
            counts = ctx.query(sql.SQL("select {} from {}").format(parts, ident(name)))[0]
            bad = {c: n for c, n in zip(cols, counts, strict=True) if n}
            if bad:
                r.problems.append(f"{where}: null or empty values {bad}")
            r.metrics[name] = {"null_or_empty": dict(zip(cols, counts, strict=True))}
        elif r.gate == "DQ4":
            for c in [key] + [c["name"] for c in t["columns"] if c.get("unique")]:
                dupes = ctx.scalar(sql.SQL("select count(*) - count(distinct {c}) from {t}").format(c=col(c), t=ident(name)))
                r.metrics[f"{name}.{c}"] = {"duplicates": dupes}
                if dupes:
                    r.problems.append(f"{where}.{c}: {dupes} duplicate values")
        elif r.gate == "DQ5":
            missing, orphans = ctx.query(
                sql.SQL(
                    "select count(*) filter (where p.{k} is null), count(*) filter (where s.{sc} is null)"
                    " from {st} s full join {pt} p on p.{k} = s.{sc}"
                ).format(k=col(key), sc=col(src_col), st=ident(src_table), pt=ident(name))
            )[0]
            r.metrics[name] = {"source_ids_without_pii": missing, "pii_rows_without_source": orphans}
            if missing or orphans:
                r.problems.append(f"{where}: {missing} source ids without a row, {orphans} rows without a source id")
        elif r.gate == "DQ6":
            rows = ctx.scalar(sql.SQL("select count(*) from {}").format(ident(name)))
            src_rows = ctx.scalar(sql.SQL("select count(*) from {}").format(ident(src_table)))
            r.metrics[name] = {"rows": rows, "source_rows": src_rows}
            if rows != src_rows:
                r.problems.append(f"{where}: {rows} rows != {src_rows} source rows")


def warehouse_rows_sha256(ctx: Context, table: str, cols: list[str]) -> str:
    """Same hash as estate.pii.generate.rows_sha256, computed from the warehouse."""
    q = sql.SQL('select {} from {} order by {} collate "C"').format(
        sql.SQL(", ").join(map(col, cols)), ident(table), col(cols[0])
    )
    rows = [dict(zip(cols, r, strict=True)) for r in ctx.query(q)]
    return rows_sha256(rows, cols)


# --------------------------------------------------------------------------- DQ7 manifest validity


def dq7(ctx: Context) -> GateResult:
    r = GateResult("DQ7", "pass")
    built = build_manifest(path_of(ctx.cfg, "spec_dir"))
    r.problems += validate_manifest(built)
    on_disk = path_of(ctx.cfg, "truth_dir") / "manifest.json"
    if not on_disk.exists():
        r.problems.append(f"{on_disk.relative_to(ROOT)} missing (run make estate)")
    else:
        disk = json.loads(on_disk.read_text(encoding="utf-8"))
        r.problems += validate_manifest({k: v for k, v in disk.items() if k != "generator"})
        if disk.get("content_sha256") != built["content_sha256"]:
            r.problems.append("truth/manifest.json is stale: it does not match the current spec (run make estate)")
    r.metrics["content_sha256"] = built["content_sha256"]
    return r


# --------------------------------------------------------------------------- DQ8 truth verification


def dq8(ctx: Context) -> GateResult:
    assert ctx.conn is not None
    r = GateResult("DQ8", "pass")
    res = run_dq8(ctx.cfg, ctx.conn)
    for o in res["outcomes"]:
        for m in o.missing_edges:
            r.problems.append(f"{o.source} changed {m}, which the manifest does not reach (missing edge)")
        for f in o.false_edges:
            r.problems.append(f"{o.source} never changed {f}, which the manifest reaches by value edges (false edge)")
        r.metrics[o.source] = {"observed": sorted(o.observed), "by_mode": o.by_mode, "seconds": o.seconds}
    r.problems += res["sample_problems"]
    r.metrics["_summary"] = {"sources": len(res["outcomes"]), "columns": res["baseline_columns"], "seconds": res["seconds"]}
    return r


# --------------------------------------------------------------------------- DQ11 determinism


def dq11(ctx: Context) -> GateResult:
    r = GateResult("DQ11", "pass")
    check_faker_version(str(ctx.pii["generator"]["version"]))
    runs = [fingerprint_in_subprocess(seed) for seed in ("1", "2")]
    r.metrics["fingerprint"] = runs[0]
    r.metrics["covers"], r.metrics["pending"] = COVERS, PENDING
    if runs[0] != runs[1]:
        diff = sorted(k for k in runs[0] if runs[0][k] != runs[1].get(k))
        r.problems.append(f"two processes with the same inputs disagree on {diff}")
    for t in ctx.pii["tables"]:
        cols = [t["key"]] + [c["name"] for c in t["columns"]]
        if warehouse_rows_sha256(ctx, t["name"], cols) != runs[0][t["name"]]:
            r.problems.append(f"{t['name']} in the warehouse differs from a fresh generation (rerun make estate)")
    problems, r.metrics["derived"] = build_check(ctx.cfg)
    r.problems.extend(problems)
    return r


# --------------------------------------------------------------------------- DQ9 isolation, DQ10 question bank


def dq9(ctx: Context) -> GateResult:
    problems, metrics = dq9_problems(warehouse_dsn(ctx.cfg))
    return GateResult("DQ9", "fail" if problems else "pass", problems, metrics)


def dq10(ctx: Context) -> GateResult:
    problems, metrics = dq10_problems()
    return GateResult("DQ10", "fail" if problems else "pass", problems, metrics)


# --------------------------------------------------------------------------- DQ12 annotation quality


def dq12(ctx: Context) -> GateResult:
    problems, metrics = dq12_problems()
    return GateResult("DQ12", "fail" if problems else "pass", problems, metrics)


GATES: dict[str, Callable[[Context], GateResult]] = {
    "DQ1": dq1,
    "DQ2": dq2,
    "DQ3": dq3,
    "DQ4": dq4,
    "DQ5": dq5,
    "DQ6": dq6,
    "DQ7": dq7,
    "DQ8": dq8,
    "DQ9": dq9,
    "DQ10": dq10,
    "DQ11": dq11,
    "DQ12": dq12,
}
NEEDS_WAREHOUSE = {"DQ2", "DQ3", "DQ4", "DQ5", "DQ6", "DQ8", "DQ9", "DQ11"}


# --------------------------------------------------------------------------- report


def data_version(sources: dict[str, Any]) -> str:
    text = "\n".join(f"{f['name']}:{f['sha256']}" for f in sorted(sources["files"], key=lambda f: f["name"]))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def drift(previous: dict[str, Any] | None, current: dict[str, Any]) -> list[str]:
    """Row-count and null-count changes since the last full report (reported, not failed)."""
    if previous is None:
        return ["no previous report"]
    out = []
    prev = {g["gate"]: g["metrics"] for g in previous["gates"]}
    cur = {g["gate"]: g["metrics"] for g in current["gates"]}
    for table, m in cur.get("DQ6", {}).items():
        old = prev.get("DQ6", {}).get(table, {})
        if old and old.get("rows") != m.get("rows"):
            out.append(f"{table}: rows {old.get('rows')} -> {m.get('rows')}")
    for table, cols in cur.get("DQ3", {}).items():
        for c, s in cols.items():
            old = prev.get("DQ3", {}).get(table, {}).get(c)
            # Raw columns carry {"nulls", ...}; PII tables carry {"null_or_empty": {...}} (checked by DQ3 itself).
            if not (isinstance(old, dict) and isinstance(s, dict) and "nulls" in old and "nulls" in s):
                continue
            if old["nulls"] != s["nulls"]:
                out.append(f"{table}.{c}: nulls {old['nulls']} -> {s['nulls']}")
    return out or ["no drift"]


def git_state() -> dict[str, Any]:
    return config_git_state()


def run_audit(cfg: Config, gates: list[str]) -> dict[str, Any]:
    sources = yaml.safe_load((path_of(cfg, "spec_dir") / "sources.yaml").read_text(encoding="utf-8"))
    conn = psycopg.connect(warehouse_dsn(cfg)) if NEEDS_WAREHOUSE & set(gates) else None
    pii = yaml.safe_load((path_of(cfg, "spec_dir") / "pii.yaml").read_text(encoding="utf-8"))
    ctx = Context(cfg, sources, pii, conn)
    results = []
    try:
        for g in gates:
            if g not in GATES:
                results.append(GateResult(g, "not-built", [f"{g} is not built yet (see docs/ROADMAP.md)"]))
                continue
            started = time.perf_counter()
            try:
                res = GATES[g](ctx)
            except (psycopg.Error, OSError, ValueError, RuntimeError) as exc:
                res = GateResult(g, "fail", [f"{type(exc).__name__}: {exc}"])
            res.status = "fail" if res.problems else "pass"
            res.seconds = round(time.perf_counter() - started, 2)
            results.append(res)
    finally:
        if conn is not None:
            conn.close()
    return {
        "generated_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "git": git_state(),
        "spec_sha256": spec_sha256(path_of(cfg, "spec_dir")),
        "data_version": data_version(sources),
        "gates_requested": gates,
        "gates": [asdict(r) for r in results],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gates", default=",".join(ALL_GATES), help="comma-separated, e.g. DQ1,DQ2")
    args = ap.parse_args(argv)
    gates = [g.strip().upper() for g in args.gates.split(",") if g.strip()]
    unknown = [g for g in gates if g not in ALL_GATES]
    if unknown:
        print(f"unknown gates: {unknown}")
        return 2
    cfg = load_config()
    report = run_audit(cfg, gates)
    out_dir = path_of(cfg, "results_dir") / "data-audit"
    out_dir.mkdir(parents=True, exist_ok=True)
    full = gates == list(ALL_GATES)
    previous_files = sorted(p for p in out_dir.glob("*.json") if not p.stem.endswith("_partial"))
    previous = json.loads(previous_files[-1].read_text(encoding="utf-8")) if previous_files else None
    report["drift_vs_previous"] = drift(previous, report) if full else ["partial run: drift not computed"]
    stamp = report["generated_at"].replace(":", "").replace("-", "")
    commit = (report["git"]["commit"] or "nocommit")[:7]
    out = out_dir / f"{stamp}_{commit}{'' if full else '_partial'}.json"
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8", newline="\n")

    for g in report["gates"]:
        secs = g["seconds"]
        print(f"{g['status'].upper():9} {g['gate']}" + (f" ({secs}s)" if secs is not None else ""))
        for p in g["problems"][:20]:
            print(f"          {p}")
        if g["metrics"].get("pending"):
            print(f"          covers {g['metrics']['covers']}; not yet {g['metrics']['pending']}")
    for d in report["drift_vs_previous"]:
        print(f"drift     {d}")
    failed = [g["gate"] for g in report["gates"] if g["status"] != "pass"]
    print(f"report    {out.relative_to(ROOT)}")
    print("PASS" if not failed else f"FAIL ({', '.join(failed)})")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
