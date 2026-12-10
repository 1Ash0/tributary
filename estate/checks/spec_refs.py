"""Reference check for `estate/spec/` (part of `make check`; a subset of DQ7).

Checks that every name the spec uses points at something the spec defines: column inputs, grains,
glossary links, metric columns, pipeline tables, assets, and that each table has one writer.
It does not check that generated SQL matches the spec (that is DQ8).

    python -m estate.checks.spec_refs estate/spec
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

TRANSFORM_TYPES = frozenset(
    {"identity", "transformation", "aggregation", "filter", "join", "window", "conditional"}
)
# A table may have two writers only when the first is pure DDL and an edge orders them.
ORDERED_WRITERS = frozenset({("estate_ingest.create_raw_tables", "estate_ingest.copy_raw")})
SPEC_FILES = ("sources.yaml", "pii.yaml", "models.yaml", "metrics.yaml", "pipelines.yaml")


@dataclass(frozen=True)
class Result:
    summary: dict[str, int]
    problems: list[str]


def load_spec(spec_dir: Path) -> dict[str, Any]:
    return {
        name.removesuffix(".yaml"): yaml.safe_load((spec_dir / name).read_text(encoding="utf-8"))
        for name in SPEC_FILES
    }


def check_spec(spec_dir: Path) -> Result:
    spec = load_spec(spec_dir)
    sources, pii, models, metrics, pipelines = (
        spec[k] for k in ("sources", "pii", "models", "metrics", "pipelines")
    )
    problems: list[str] = []

    tables: dict[str, list[str]] = {}
    for f in sources["files"]:
        tables[f["table"]] = list(f["columns"])
    for t in pii["tables"]:
        tables[t["name"]] = [t["key"]] + [c["name"] for c in t["columns"]]
    pii_cols = {f"{t['name']}.{c['name']}" for t in pii["tables"] for c in t["columns"] if c.get("pii")}
    pii_cols |= {e["column"] for e in pii["real_columns_treated_as_sensitive"] if e.get("pii")}

    def col_exists(ref: str) -> bool:
        table, _, col = ref.rpartition(".")
        return col in tables.get(table, [])

    for m in models["models"]:
        name, cols, froms = m["name"], [c["name"] for c in m["columns"]], set(m["from"])
        if name in tables:
            problems.append(f"{name}: defined twice")
        problems += [f"{name}: grain column {g} is not a column" for g in m["grain"] if g not in cols]
        problems += [
            f"{name}: from {f} is not defined earlier (order or typo)"
            for f in sorted(froms)
            if f not in tables
        ]
        refs = [(c["name"], i) for c in m["columns"] for i in c["inputs"]]
        refs += [("indirect", i) for d in m.get("indirect", []) for i in d["inputs"]]
        for c in m["columns"]:
            where = f"{name}.{c['name']}"
            if c["type"] not in TRANSFORM_TYPES:
                problems.append(f"{where}: unknown type {c['type']}")
            if not c["inputs"] and c["type"] != "transformation":
                problems.append(f"{where}: no inputs but type {c['type']}")
            if c.get("pii") and not any(i in pii_cols for i in c["inputs"]):
                problems.append(f"{where}: pii column with no pii input")
        for col, ref in refs:
            if not col_exists(ref):
                problems.append(f"{name}.{col}: input {ref} does not exist")
            elif ref.rpartition(".")[0] not in froms:
                problems.append(f"{name}.{col}: input {ref} comes from a table missing in `from`")
        tables[name] = cols
        pii_cols |= {f"{name}.{c['name']}" for c in m["columns"] if c.get("pii")}

    for met in metrics["metrics"]:
        problems += [
            f"metric {met['id']}: {r} does not exist"
            for r in [*met["columns"], met["owner_model"]]
            if not col_exists(r)
        ]
    for term in metrics["glossary"]:
        problems += [
            f"glossary {term['term']}: {r} does not exist" for r in term["links"] if not col_exists(r)
        ]
    for s in pii["perturbation_sample"]:
        problems += [
            f"perturbation sample: {r} does not exist"
            for r in [s["source"], *s["expected_downstream"]]
            if not col_exists(r)
        ]

    writers: dict[str, list[str]] = {}
    task_ids: set[str] = set()
    for dag in pipelines["dags"]:
        names = {t["id"] for t in dag["tasks"]}
        for t in dag["tasks"]:
            tid = f"{dag['id']}.{t['id']}"
            task_ids.add(tid)
            if t["ol_coverage"] not in pipelines["ol_coverage_tags"]:
                problems.append(f"{tid}: unknown ol_coverage {t['ol_coverage']}")
            for ref in t["inputs"] + t["outputs"]:
                if not ref.startswith("file:") and ref not in tables:
                    problems.append(f"{tid}: table {ref} is not defined")
            for ref in t["outputs"]:
                if not ref.startswith("file:"):
                    writers.setdefault(ref, []).append(tid)
        for edge in dag.get("edges", []):
            a, _, b = edge.partition(">>")
            if a not in names or b not in names:
                problems.append(f"{dag['id']}: edge {edge} names a missing task")

    for table, ws in writers.items():
        if len(ws) > 1 and tuple(ws) not in ORDERED_WRITERS:
            problems.append(f"{table}: written by several tasks without an approved ordering: {ws}")
    for m in models["models"]:
        if m["name"] not in writers:
            problems.append(f"{m['name']}: no task outputs it")
        elif "built_by" in m and m["built_by"] not in writers[m["name"]]:
            problems.append(f"{m['name']}: built_by {m['built_by']} but that task does not output it")

    assets = {a["name"] for a in pipelines["assets"]}
    problems += [
        f"asset {a['name']}: producer {a['produced_by']} does not exist"
        for a in pipelines["assets"]
        if a["produced_by"] not in task_ids
    ]
    for dag in pipelines["dags"]:
        sched = dag["schedule"] if isinstance(dag["schedule"], list) else [dag["schedule"]]
        problems += [
            f"{dag['id']}: schedule asset {s[6:]} is not defined"
            for s in sched
            if s.startswith("asset:") and s[6:] not in assets
        ]

    summary = {
        "models": len(models["models"]),
        "columns": sum(len(m["columns"]) for m in models["models"]),
        "dags": len(pipelines["dags"]),
        "tasks": sum(len(d["tasks"]) for d in pipelines["dags"]),
        "assets": len(assets),
    }
    return Result(summary, problems)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    result = check_spec(Path(args[0] if args else "estate/spec"))
    print(" ".join(f"{k}={v}" for k, v in result.summary.items()))
    for p in result.problems:
        print("PROBLEM", p)
    print("PASS" if not result.problems else f"FAIL ({len(result.problems)} problems)")
    return 1 if result.problems else 0


if __name__ == "__main__":
    sys.exit(main())
