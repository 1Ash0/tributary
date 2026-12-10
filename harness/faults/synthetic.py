"""C9 synthetic fault injector: applies seeded fault recipes to a COPY of a lakehouse (the original is never
touched). Faults are appended as ordinary facts (bitemporal: closes and new versions), so an agent cannot tell a
faulted fact from a real one by its shape. The injection log (recipe, targets) stays harness-side.

Recipes (each with a stable id):
  drop_edge     close a current lineage_column edge
  false_edge    add a lineage_column edge between two unrelated columns
  wrong_type    replace an edge's transform_type
  drop_tag      close a current tagged_as edge (a PII tag fails to propagate)
  wrong_tag     tag a column that has no tag
  stale_definition  replace a glossary definition with another term's

Real recipes mined from corpus history are not built yet (ADR-025).
"""

from __future__ import annotations

import json
import random
import shutil
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from lakehouse.store import SCHEMAS, Lakehouse

RECIPES = ("drop_edge", "false_edge", "wrong_type", "drop_tag", "wrong_tag", "stale_definition")
TYPES = ("identity", "transformation", "conditional", "window", "aggregation")


@dataclass(frozen=True)
class Injection:
    recipe: str
    target: str
    detail: str


def copy_lakehouse(src: Path, dst: Path) -> Lakehouse:
    """A private, independent copy: every row of every table re-appended (recorded_at kept) into a fresh lakehouse.
    A file copy is not safe: Iceberg manifests hold absolute paths to the original's data files."""
    if dst.exists():
        shutil.rmtree(dst)
    old, new = Lakehouse.open(src), Lakehouse.open(dst)
    for name in SCHEMAS:
        rows = old.arrow(name).to_pylist()
        if rows:
            new.append(name, rows)
    return new


def inject(lh: Lakehouse, recipe: str, n: int, seed: int, at: datetime | None = None) -> list[Injection]:
    if recipe not in RECIPES:
        raise ValueError(f"unknown recipe {recipe}")
    rng = random.Random(f"{seed}:{recipe}")
    ts = at or datetime.now(UTC)
    edges = lh.current_edges(as_of=ts)
    cols = sorted({e["dst_id"] for e in edges if e["kind"] == "has_column"})
    lineage = sorted((e for e in edges if e["kind"] == "lineage_column"), key=lambda e: e["edge_id"])
    tags = sorted((e for e in edges if e["kind"] == "tagged_as"), key=lambda e: e["edge_id"])
    out: list[Injection] = []
    ref = f"fault:{recipe}:{seed}"
    if recipe == "drop_edge":
        for e in rng.sample(lineage, min(n, len(lineage))):
            lh.close_edges([(e["src_id"], e["dst_id"], e["kind"], e["transform_type"], e["provenance"])], ts, ts)
            out.append(Injection(recipe, f"{e['src_id']}->{e['dst_id']}", "closed"))
    elif recipe == "false_edge":
        existing = {(e["src_id"], e["dst_id"]) for e in lineage}
        while len(out) < n and len(cols) > 1:
            a, b = rng.sample(cols, 2)
            if (a, b) in existing or a.rsplit(".", 1)[0] == b.rsplit(".", 1)[0]:
                continue
            existing.add((a, b))
            lh.append_facts(
                edges=[
                    {
                        "src_id": a,
                        "dst_id": b,
                        "kind": "lineage_column",
                        "transform_type": "identity",
                        "provenance": "parsed-sql",
                        "source_ref": ref,
                    }
                ],
                recorded_at=ts,
            )
            out.append(Injection(recipe, f"{a}->{b}", "added"))
    elif recipe == "wrong_type":
        for e in rng.sample(lineage, min(n, len(lineage))):
            new = rng.choice([t for t in TYPES if t != e["transform_type"]])
            lh.close_edges([(e["src_id"], e["dst_id"], e["kind"], e["transform_type"], e["provenance"])], ts, ts)
            lh.append_facts(
                edges=[
                    {k: e[k] for k in ("src_id", "dst_id", "kind", "provenance", "confidence")}
                    | {"transform_type": new, "source_ref": ref}
                ],
                recorded_at=ts,
            )
            out.append(Injection(recipe, f"{e['src_id']}->{e['dst_id']}", f"{e['transform_type']}->{new}"))
    elif recipe == "drop_tag":
        for e in rng.sample(tags, min(n, len(tags))):
            lh.close_edges([(e["src_id"], e["dst_id"], e["kind"], e["transform_type"], e["provenance"])], ts, ts)
            out.append(Injection(recipe, e["src_id"], e["dst_id"]))
    elif recipe == "wrong_tag":
        tagged = {e["src_id"] for e in tags}
        for c in rng.sample([c for c in cols if c not in tagged], n):
            lh.append_facts(
                edges=[
                    {
                        "src_id": c,
                        "dst_id": "classification:pii:email",
                        "kind": "tagged_as",
                        "provenance": "parsed-sql",
                        "source_ref": ref,
                    }
                ],
                recorded_at=ts,
            )
            out.append(Injection(recipe, c, "classification:pii:email"))
    elif recipe == "stale_definition":
        terms = sorted((e for e in lh.current_entities(ts) if e["kind"] == "term"), key=lambda e: e["qualified_name"])
        for e in rng.sample(terms, min(n, len(terms))):
            other = rng.choice([t for t in terms if t is not e])
            lh.append("entities", [e | {"attrs_json": other["attrs_json"], "recorded_at": ts, "source_ref": ref}])
            out.append(Injection(recipe, e["qualified_name"], f"definition of {other['qualified_name']}"))
    return out


def write_log(path: Path, injections: list[Injection], meta: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(meta | {"injections": [asdict(i) for i in injections]}, indent=2), encoding="utf-8")
