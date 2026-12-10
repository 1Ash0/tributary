"""Build the truth manifest from `estate/spec/` (DATA.md §3.2). The manifest is generated, never hand-edited.

    python -m estate.generator.manifest            # writes <truth_dir>/manifest.json, then validates it (DQ7)

Determinism (DQ11): every list is sorted and the JSON is canonical, so the same spec and the same raw-file
hashes give the same `content_sha256` in any process. The generator commit is recorded beside the content
hash but is not part of it.

Edges:
- `column_edges`: an output column's value depends on an input column. Type = the output column's
  transformation type in `models.yaml`.
- `indirect_edges`: an input column decides which rows a model has (join keys, filters) without being part
  of any value. They point at the output table, not at a column; scoring decides how to expand them.
- `table_edges`: one per (input, output) dataset. `via` = `load` (source file to raw table), `pii-injection`,
  `model` (models.yaml `from`), or `task` (a file written by a single-output task). Task input/output lists
  stay in `tasks` as task-level truth and do not create table edges for warehouse tables.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tomllib
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from estate.checks.manifest_validity import validate_manifest
from estate.checks.spec_refs import check_spec, load_spec

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_VERSION = 1
Manifest = dict[str, Any]


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def spec_sha256(spec_dir: Path) -> str:
    """Hash of every spec file (name and bytes, with line endings normalised), in name order."""
    h = hashlib.sha256()
    for path in sorted(spec_dir.glob("*.yaml")):
        h.update(path.name.encode("utf-8") + b"\0")
        h.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


def table_of(column_ref: str) -> str:
    return column_ref.rpartition(".")[0]


def build_manifest(spec_dir: Path) -> Manifest:
    """Pure function of the spec directory. Raises ValueError if the spec fails its reference check."""
    refs = check_spec(spec_dir)
    if refs.problems:
        raise ValueError("spec reference check failed:\n" + "\n".join(refs.problems))
    spec = load_spec(spec_dir)
    sources, pii, models, metrics, pipelines = (
        spec[k] for k in ("sources", "pii", "models", "metrics", "pipelines")
    )

    datasets: list[dict[str, Any]] = []
    column_edges: list[dict[str, str]] = []
    indirect_edges: list[dict[str, str]] = []
    table_edges: set[tuple[str, str, str]] = set()
    pii_columns: dict[str, dict[str, str]] = {}

    for f in sources["files"]:
        datasets.append(
            {
                "name": f["table"],
                "layer": "raw",
                "built_by": "load",
                "source_file": f"{sources['raw_dir']}/{f['name']}",
                "source_sha256": f["sha256"],
                "rows": f["rows"],
                "columns": [{"name": c} for c in f["columns"]],
            }
        )
        table_edges.add((f"file:{sources['raw_dir']}/{f['name']}", f["table"], "load"))
    for e in pii["real_columns_treated_as_sensitive"]:
        if e.get("pii"):
            pii_columns[e["column"]] = {"origin": e.get("origin", "real"), "kind": e.get("kind", "unknown")}

    gen = pii["generator"]
    for t in pii["tables"]:
        cols = [{"name": t["key"]}] + [
            {"name": c["name"], "pii": bool(c["pii"]), "origin": c["origin"], "kind": c["kind"]}
            for c in t["columns"]
        ]
        datasets.append({"name": t["name"], "layer": "pii", "built_by": "pii-injection", "columns": cols})
        column_edges.append(
            {
                "src": t["source_keys"],
                "dst": f"{t['name']}.{t['key']}",
                "type": "identity",
                "model": t["name"],
            }
        )
        table_edges.add((table_of(t["source_keys"]), t["name"], "pii-injection"))
        for c in t["columns"]:
            if c["pii"]:
                pii_columns[f"{t['name']}.{c['name']}"] = {"origin": c["origin"], "kind": c["kind"]}

    for m in models["models"]:
        name = m["name"]
        cols = []
        for c in m["columns"]:
            col: dict[str, Any] = {"name": c["name"], "type": c["type"]}
            if c.get("pii"):
                col |= {"pii": True, "origin": c["origin"]}
            cols.append(col)
            for src in c["inputs"]:
                column_edges.append(
                    {"src": src, "dst": f"{name}.{c['name']}", "type": c["type"], "model": name}
                )
        for d in m.get("indirect", []):
            for src in d["inputs"]:
                indirect_edges.append({"src": src, "dst_dataset": name, "type": d["type"]})
        inputs = set(m["from"])
        for t in sorted(inputs):
            table_edges.add((t, name, "model"))
        datasets.append(
            {
                "name": name,
                "layer": name.split(".", 1)[0],
                "built_by": m.get("built_by", "dbt"),
                "materialized": m["materialized"],
                "grain": list(m["grain"]),
                "columns": cols,
            }
        )

    tasks = []
    for dag in pipelines["dags"]:
        for t in dag["tasks"]:
            tasks.append(
                {
                    "id": f"{dag['id']}.{t['id']}",
                    "dag": dag["id"],
                    "operator": t["operator"],
                    "inputs": sorted(t["inputs"]),
                    "outputs": sorted(t["outputs"]),
                }
            )
            # A task's input/output lists are task-level truth, not table lineage: a dbt task that reads 10
            # tables and writes 8 does not make every output depend on every input. Table lineage for
            # warehouse tables comes from models.yaml. Only a file written by a single-output task (no model
            # defines it) gets table edges here, from every input of that task.
            file_outputs = [o for o in t["outputs"] if o.startswith("file:")]
            if file_outputs and len(t["outputs"]) > 1:
                raise ValueError(
                    f"{dag['id']}.{t['id']}: file output in a multi-output task; lineage ambiguous"
                )
            for dst in file_outputs:
                for src in t["inputs"]:
                    table_edges.add((src, dst, "task"))

    propagation = pii["propagation_policy"]
    overrides = {o["column"] for o in models.get("pii_override") or []}
    pii_locations = [
        {
            "column": col,
            **meta,
            "propagates_to": sorted(
                propagate(col, column_edges, set(propagation["carries"]), overrides) - {col}
            ),
        }
        for col, meta in pii_columns.items()
    ]

    body: Manifest = {
        "manifest_version": MANIFEST_VERSION,
        "spec_sha256": spec_sha256(spec_dir),
        "data_version": {f["name"]: f["sha256"] for f in sources["files"]},
        "tier": sources["tier"],
        "pii_generator": {k: gen[k] for k in ("library", "version", "locale", "seed")},
        "datasets": sorted(datasets, key=lambda d: d["name"]),
        "column_edges": sorted(column_edges, key=lambda e: (e["dst"], e["src"])),
        "indirect_edges": sorted(indirect_edges, key=lambda e: (e["dst_dataset"], e["src"], e["type"])),
        "table_edges": [{"src": s, "dst": d, "via": v} for s, d, v in sorted(table_edges)],
        "pii": sorted(pii_locations, key=lambda p: p["column"]),
        "pii_policy": {"carries": sorted(propagation["carries"]), "stops": sorted(propagation["stops"])},
        "glossary": sorted(
            (
                {"term": g["term"], "definition": g["definition"], "links": sorted(g["links"])}
                for g in metrics["glossary"]
            ),
            key=lambda g: g["term"],
        ),
        "metrics": sorted(
            (
                {k: m[k] for k in ("id", "name", "owner_model", "sql", "decision")}
                | {"columns": sorted(m["columns"])}
                for m in metrics["metrics"]
            ),
            key=lambda m: m["id"],
        ),
        "tasks": sorted(tasks, key=lambda t: t["id"]),
        "assets": sorted(
            ({"name": a["name"], "produced_by": a["produced_by"]} for a in pipelines["assets"]),
            key=lambda a: a["name"],
        ),
    }
    return {"content_sha256": sha256_text(canonical_json(body)), **body}


def propagate(
    source: str, edges: Iterable[dict[str, str]], carries: set[str], overrides: set[str]
) -> set[str]:
    """Columns a PII value reaches from `source` along PII-carrying edges or into overridden columns."""
    by_src: dict[str, list[dict[str, str]]] = {}
    for e in edges:
        by_src.setdefault(e["src"], []).append(e)
    seen, stack = {source}, [source]
    while stack:
        for e in by_src.get(stack.pop(), []):
            if (e["type"] in carries or e["dst"] in overrides) and e["dst"] not in seen:
                seen.add(e["dst"])
                stack.append(e["dst"])
    return seen


def generator_commit() -> dict[str, Any]:
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT, check=False)
    dirty = subprocess.run(
        ["git", "status", "--porcelain"], capture_output=True, text=True, cwd=ROOT, check=False
    )
    return {"commit": head.stdout.strip() or None, "dirty": bool(dirty.stdout.strip())}


def write_manifest(manifest: Manifest, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    out = {"generator": generator_commit(), **manifest}
    path.write_text(
        json.dumps(out, sort_keys=True, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n"
    )


def main(argv: list[str] | None = None) -> int:
    cfg = tomllib.loads((ROOT / "tributary.toml").read_text(encoding="utf-8"))
    spec_dir, truth_dir = ROOT / cfg["paths"]["spec_dir"], ROOT / cfg["paths"]["truth_dir"]
    manifest = build_manifest(spec_dir)
    problems = validate_manifest(manifest)
    for p in problems:
        print("DQ7 PROBLEM", p)
    if problems:
        print(f"FAIL: manifest not written ({len(problems)} DQ7 problems)")
        return 1
    path = truth_dir / "manifest.json"
    write_manifest(manifest, path)
    print(
        f"wrote {path.relative_to(ROOT)}: content_sha256={manifest['content_sha256']} "
        f"datasets={len(manifest['datasets'])} column_edges={len(manifest['column_edges'])} "
        f"indirect_edges={len(manifest['indirect_edges'])} table_edges={len(manifest['table_edges'])} "
        f"pii={len(manifest['pii'])} tasks={len(manifest['tasks'])}"
    )
    print("DQ7 manifest validity: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
