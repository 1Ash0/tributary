"""DQ7 manifest validity (DATA.md §4), run on the generated manifest itself.

Every truth edge references an existing column; no dangling PII, glossary or metric links; PII flags agree
with PII propagation; the table graph is acyclic; the content hash matches the content.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

TRANSFORM_TYPES = frozenset(
    {"identity", "transformation", "aggregation", "filter", "join", "window", "conditional"}
)
INDIRECT_TYPES = frozenset({"filter", "join"})


def _content_hash(manifest: dict[str, Any]) -> str:
    body = {k: v for k, v in manifest.items() if k not in ("content_sha256", "generator")}
    text = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def find_cycle(edges: list[tuple[str, str]]) -> list[str] | None:
    """Return one cycle as a node list, or None. Iterative DFS, deterministic order."""
    graph: dict[str, list[str]] = {}
    for s, d in edges:
        graph.setdefault(s, []).append(d)
        graph.setdefault(d, [])
    state: dict[str, int] = {}  # 1 = on stack, 2 = done
    for root in sorted(graph):
        if state.get(root):
            continue
        path, iters = [root], [iter(sorted(graph[root]))]
        state[root] = 1
        while iters:
            nxt = next(iters[-1], None)
            if nxt is None:
                state[path.pop()] = 2
                iters.pop()
            elif state.get(nxt) == 1:
                return [*path[path.index(nxt) :], nxt]
            elif not state.get(nxt):
                state[nxt] = 1
                path.append(nxt)
                iters.append(iter(sorted(graph[nxt])))
    return None


def validate_manifest(manifest: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    columns: dict[str, dict[str, Any]] = {}
    for d in manifest["datasets"]:
        for c in d["columns"]:
            columns[f"{d['name']}.{c['name']}"] = c
    datasets = {d["name"] for d in manifest["datasets"]}

    def need_col(ref: str, where: str) -> None:
        if ref not in columns:
            problems.append(f"{where}: column {ref} does not exist")

    def need_table(ref: str, where: str) -> None:
        if not ref.startswith("file:") and ref not in datasets:
            problems.append(f"{where}: dataset {ref} does not exist")

    for e in manifest["column_edges"]:
        need_col(e["src"], "column edge")
        need_col(e["dst"], "column edge")
        if e["type"] not in TRANSFORM_TYPES:
            problems.append(f"column edge {e['src']} -> {e['dst']}: unknown type {e['type']}")
    for e in manifest["indirect_edges"]:
        need_col(e["src"], "indirect edge")
        need_table(e["dst_dataset"], "indirect edge")
        if e["type"] not in INDIRECT_TYPES:
            problems.append(
                f"indirect edge {e['src']} -> {e['dst_dataset']}: type {e['type']} is not indirect"
            )
    for e in manifest["table_edges"]:
        need_table(e["src"], "table edge")
        need_table(e["dst"], "table edge")

    pii_reached: set[str] = set()
    for p in manifest["pii"]:
        need_col(p["column"], "pii location")
        for t in p["propagates_to"]:
            need_col(t, f"pii propagation from {p['column']}")
            pii_reached.add(t)
            if t in columns and not columns[t].get("pii"):
                problems.append(f"pii propagation reaches {t} from {p['column']}, but {t} is not flagged pii")
    pii_sources = {p["column"] for p in manifest["pii"]}
    for ref, c in columns.items():
        if c.get("pii") and ref not in pii_sources | pii_reached:
            problems.append(f"{ref} is flagged pii but no pii location reaches it")

    for g in manifest["glossary"]:
        for ref in g["links"]:
            need_col(ref, f"glossary {g['term']}")
    for m in manifest["metrics"]:
        need_col(m["owner_model"], f"metric {m['id']} owner")
        for ref in m["columns"]:
            need_col(ref, f"metric {m['id']}")
    tasks = {t["id"] for t in manifest["tasks"]}
    for t in manifest["tasks"]:
        for ref in t["inputs"] + t["outputs"]:
            need_table(ref, f"task {t['id']}")
    for a in manifest["assets"]:
        if a["produced_by"] not in tasks:
            problems.append(f"asset {a['name']}: producer {a['produced_by']} is not a task")

    cycle = find_cycle(
        [(e["src"], e["dst"]) for e in manifest["table_edges"] if not e["src"].startswith("file:")]
    )
    if cycle:
        problems.append("table graph has a cycle: " + " -> ".join(cycle))
    if manifest.get("content_sha256") != _content_hash(manifest):
        problems.append("content_sha256 does not match the manifest content (edited by hand?)")
    return problems
