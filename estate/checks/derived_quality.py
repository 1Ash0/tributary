"""DQ3, DQ4, DQ5 and DQ6 on the Estate's derived layer (staging and marts), from estate/checks/derived.yaml.

DQ3 nulls:      exact null count per column (a column not declared must have none).
DQ4 grain:      the grain declared in estate/spec/models.yaml is unique and never null.
DQ5 references: declared foreign keys between derived tables resolve.
DQ6 sanity:     exact row counts, row rules with pinned exceptions, and reconciliations across marts.

Every query only reads. `declaration_problems` checks the file against the spec without a database.

    python -m estate.checks.derived_quality    # runs every section and prints the result as JSON
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import psycopg
import yaml
from psycopg import sql

from tools.config import ROOT, load_config, path_of, warehouse_dsn

DECLARED = ROOT / "estate" / "checks" / "derived.yaml"
Result = tuple[list[str], dict[str, Any]]


def load(path: Path = DECLARED) -> dict[str, Any]:
    out: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return out


def models(spec_dir: Path) -> dict[str, dict[str, Any]]:
    ms = yaml.safe_load((spec_dir / "models.yaml").read_text(encoding="utf-8"))["models"]
    return {m["name"]: m for m in ms}


def ident(table: str) -> sql.Identifier:
    schema, _, name = table.partition(".")
    return sql.Identifier(schema, name)


def declaration_problems(decl: dict[str, Any], spec: dict[str, dict[str, Any]]) -> list[str]:
    """Names in the declaration that the spec does not define, and spec tables the declaration leaves out."""
    problems: list[str] = []
    cols = {t: {c["name"] for c in m["columns"]} for t, m in spec.items()}
    for t in sorted(set(spec) - set(decl["tables"])):
        problems.append(f"{t} is in the spec but not declared in derived.yaml")
    for t, d in decl["tables"].items():
        if t not in spec:
            problems.append(f"{t} is declared but not in the spec")
            continue
        for c in d.get("nulls") or {}:
            if c not in cols[t]:
                problems.append(f"{t}.{c}: null count declared for a column the spec does not define")
        if "rows" not in d and spec[t].get("materialized") != "append_only":
            problems.append(f"{t}: no row count declared (only append-only tables may omit it)")
        for rule in d.get("rules") or []:
            if "allowed" in rule and not rule.get("why"):
                problems.append(f"{t}: rule {rule['sql']!r} pins {rule['allowed']} exceptions without a reason")
    for fk in decl.get("foreign_keys") or []:
        for side in ("child", "parent"):
            t, _, c = fk[side].rpartition(".")
            if c not in cols.get(t, set()):
                problems.append(f"foreign key {side} {fk[side]} is not a column in the spec")
    for g in decl.get("reconcile") or []:
        if len(g["queries"]) < 2:
            problems.append(f"reconcile group {g['name']!r} needs at least two queries")
    return problems


def dq3_nulls(conn: psycopg.Connection[Any], decl: dict[str, Any], spec: dict[str, dict[str, Any]]) -> Result:
    problems: list[str] = []
    metrics: dict[str, Any] = {}
    for t, d in decl["tables"].items():
        names = [c["name"] for c in spec[t]["columns"]]
        parts = sql.SQL(", ").join(sql.SQL("count(*) - count({})").format(sql.Identifier(c)) for c in names)
        row = conn.execute(sql.SQL("select {} from {}").format(parts, ident(t))).fetchone()
        assert row is not None
        expected = d.get("nulls") or {}
        found = {c: int(n) for c, n in zip(names, row, strict=True) if n}
        metrics[t] = found
        for c in names:
            if found.get(c, 0) != expected.get(c, 0):
                problems.append(f"{t}.{c}: {found.get(c, 0)} nulls, declared {expected.get(c, 0)}")
    return problems, metrics


def dq4_grains(conn: psycopg.Connection[Any], decl: dict[str, Any], spec: dict[str, dict[str, Any]]) -> Result:
    problems: list[str] = []
    metrics: dict[str, Any] = {}
    for t in decl["tables"]:
        grain = spec[t]["grain"]
        cols = sql.SQL(", ").join(map(sql.Identifier, grain))
        any_null = sql.SQL(" or ").join(sql.SQL("{} is null").format(sql.Identifier(c)) for c in grain)
        dupes = conn.execute(
            sql.SQL("select count(*) from (select {c} from {t} group by {c} having count(*) > 1) d").format(
                c=cols, t=ident(t)
            )
        ).fetchone()
        nulls = conn.execute(sql.SQL("select count(*) from {} where {}").format(ident(t), any_null)).fetchone()
        assert dupes is not None and nulls is not None
        metrics[t] = {"grain": grain, "duplicate_groups": dupes[0], "null_keys": nulls[0]}
        if dupes[0] or nulls[0]:
            problems.append(f"{t} grain {grain}: {dupes[0]} duplicate groups, {nulls[0]} null keys")
    return problems, metrics


def dq5_references(conn: psycopg.Connection[Any], decl: dict[str, Any]) -> Result:
    problems: list[str] = []
    metrics: dict[str, Any] = {}
    for fk in decl.get("foreign_keys") or []:
        ct, _, cc = fk["child"].rpartition(".")
        pt, _, pc = fk["parent"].rpartition(".")
        row = conn.execute(
            sql.SQL(
                "select count(*) from {ct} c left join (select distinct {pc} as k from {pt}) p on p.k = c.{cc}"
                " where c.{cc} is not null and p.k is null"
            ).format(ct=ident(ct), cc=sql.Identifier(cc), pt=ident(pt), pc=sql.Identifier(pc))
        ).fetchone()
        assert row is not None
        key = f"{fk['child']} -> {fk['parent']}"
        metrics[key] = {"orphans": row[0]}
        if row[0]:
            problems.append(f"{key}: {row[0]} orphan rows")
    return problems, metrics


def dq6_sanity(conn: psycopg.Connection[Any], decl: dict[str, Any]) -> Result:
    problems: list[str] = []
    metrics: dict[str, Any] = {"rows": {}, "rules": {}, "reconcile": {}}
    for t, d in decl["tables"].items():
        row = conn.execute(sql.SQL("select count(*) from {}").format(ident(t))).fetchone()
        assert row is not None
        metrics["rows"][t] = row[0]
        if "rows" in d and row[0] != d["rows"]:
            problems.append(f"{t}: {row[0]} rows, declared {d['rows']}")
        for rule in d.get("rules") or []:
            bad = conn.execute(
                sql.SQL("select count(*) from {} where not coalesce(({}), true)").format(ident(t), sql.SQL(rule["sql"]))
            ).fetchone()
            assert bad is not None
            allowed = int(rule.get("allowed", 0))
            metrics["rules"][f"{t}: {rule['sql']}"] = bad[0]
            if bad[0] != allowed:
                problems.append(f"{t}: {bad[0]} rows break {rule['sql']!r}, {allowed} allowed")
    for g in decl.get("reconcile") or []:
        values = []
        for q in g["queries"]:
            v = conn.execute(sql.SQL(q)).fetchone()
            values.append(None if v is None else v[0])
        metrics["reconcile"][g["name"]] = [str(v) for v in values]
        if len(set(values)) != 1:
            problems.append(f"{g['name']}: {[str(v) for v in values]}")
    return problems, metrics


GATES = ("DQ3", "DQ4", "DQ5", "DQ6")


def gate(conn: psycopg.Connection[Any], spec_dir: Path, name: str, path: Path = DECLARED) -> Result:
    """One gate's derived-layer section. A declaration that does not match the spec fails every gate."""
    decl, spec = load(path), models(spec_dir)
    if bad := declaration_problems(decl, spec):
        return bad, {}
    if name == "DQ3":
        return dq3_nulls(conn, decl, spec)
    if name == "DQ4":
        return dq4_grains(conn, decl, spec)
    if name == "DQ5":
        return dq5_references(conn, decl)
    return dq6_sanity(conn, decl)


def main() -> int:
    cfg = load_config()
    with psycopg.connect(warehouse_dsn(cfg)) as conn:
        conn.read_only = True
        out = {g: gate(conn, path_of(cfg, "spec_dir"), g) for g in GATES}
    print(json.dumps({g: {"problems": p, "metrics": m} for g, (p, m) in out.items()}, indent=2, default=str))
    return 1 if any(p for p, _ in out.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
