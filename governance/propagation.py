"""C7 classification propagation along column lineage (gate G23).

A tag on a column flows to every column that lineage says is computed from it, if the edge's transformation type
is in `carries`. Indirect edges (filter/join/group_by into a table) never carry a value tag. Propagation is a
fixed point over the graph, with the path recorded so every derived tag can be explained.

Seeds come from declarations (estate/spec/pii.yaml, provenance `declared`); lineage comes from the lakehouse.
A propagated tag takes the provenance of the first lineage edge on its path (the edge that left the declared
seed); the full path is kept, so every edge's own provenance stays inspectable in the lakehouse.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import yaml

from tools.config import ROOT

PII_SPEC = ROOT / "estate" / "spec" / "pii.yaml"


@dataclass(frozen=True)
class Tag:
    column: str
    tag: str  # e.g. "pii:email"
    path: tuple[str, ...]  # seed column first
    provenance: str


def declared_seeds(spec: dict[str, Any] | None = None) -> list[Tag]:
    spec = spec or yaml.safe_load(PII_SPEC.read_text(encoding="utf-8"))
    out = []
    for t in spec["tables"]:
        for c in t["columns"]:
            if c.get("pii"):
                col = f"{t['name']}.{c['name']}"
                out.append(Tag(col, f"pii:{c['kind']}", (col,), "declared"))
    for c in spec.get("real_columns_treated_as_sensitive", []):
        if c.get("pii"):
            out.append(Tag(c["column"], f"pii:{c['kind']}", (c["column"],), "declared"))
    return out


def declared_policy(spec: dict[str, Any] | None = None) -> frozenset[str]:
    spec = spec or yaml.safe_load(PII_SPEC.read_text(encoding="utf-8"))
    return frozenset(spec["propagation_policy"]["carries"])


def propagate(seeds: Iterable[Tag], edges: Iterable[tuple[str, str, str, str]], carries: frozenset[str]) -> list[Tag]:
    """edges = (src column, dst column, transform_type, provenance). Returns seeds plus every derived tag
    (shortest path per (column, tag))."""
    out: dict[tuple[str, str], Tag] = {}
    nxt: dict[str, list[tuple[str, str, str]]] = {}
    for src, dst, ttype, prov in edges:
        if ttype in carries:
            nxt.setdefault(src, []).append((dst, ttype, prov))
    queue = deque(seeds)
    while queue:
        t = queue.popleft()
        if (t.column, t.tag) in out:
            continue
        out[(t.column, t.tag)] = t
        for dst, _, prov in nxt.get(t.column, []):
            if (dst, t.tag) not in out:
                queue.append(Tag(dst, t.tag, (*t.path, dst), prov if t.provenance == "declared" else t.provenance))
    return sorted(out.values(), key=lambda t: (t.column, t.tag))
