"""Oracle lakehouse for "true context" arms (E2): the truth manifest's lineage, tags and glossary links written as
facts into a SEPARATE lakehouse directory. Only a registered experiment arm may point an agent at it.

ADR-026 (resolving ADR-025) allows this as a narrow exception to rule 6: built per run inside the bundle
directory, context facts only (never questions or answers), every fact's source_ref starting `oracle:`, and the
agent process still guarded. The graph contains everything the answers are computed from; that is the arm's
point (an upper bound with perfect metadata). Facts carry provenance `declared`.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from lakehouse.store import Lakehouse, dumps
from tools.config import ROOT


def build_oracle(root: Path, manifest_path: Path = ROOT / "truth" / "manifest.json") -> Lakehouse:
    m = json.loads(manifest_path.read_text(encoding="utf-8"))
    if root.exists():
        shutil.rmtree(root)
    lh = Lakehouse.open(root)
    ref = "oracle:manifest"
    edges = [
        {
            "src_id": e["src"],
            "dst_id": e["dst"],
            "kind": "lineage_column",
            "transform_type": e["type"],
            "provenance": "declared",
            "source_ref": ref,
        }
        for e in m["column_edges"]
    ]
    edges += [
        {
            "src_id": e["src"],
            "dst_id": e["dst_dataset"],
            "kind": "lineage_indirect",
            "transform_type": e["type"],
            "provenance": "declared",
            "source_ref": ref,
        }
        for e in m["indirect_edges"]
    ]
    for p in m["pii"]:
        for col in [p["column"], *p.get("propagates_to", [])]:
            edges.append(
                {
                    "src_id": col,
                    "dst_id": f"classification:pii:{p['kind']}",
                    "kind": "tagged_as",
                    "provenance": "declared",
                    "source_ref": ref,
                }
            )
    for t in m["glossary"]:
        edges += [
            {
                "src_id": col,
                "dst_id": f"term:{t['term']}",
                "kind": "linked_term",
                "provenance": "declared",
                "source_ref": ref,
            }
            for col in t["links"]
        ]
    ents = [
        {
            "kind": "term",
            "qualified_name": t["term"],
            "attrs_json": dumps({"definition": t["definition"], "links": t["links"]}),
            "provenance": "declared",
            "source_ref": ref,
        }
        for t in m["glossary"]
    ]
    for d in m["datasets"]:
        ents.append({"kind": "dataset", "qualified_name": d["name"], "provenance": "declared", "source_ref": ref})
        for c in d.get("columns", []):
            ents.append(
                {
                    "kind": "column",
                    "qualified_name": f"{d['name']}.{c['name']}",
                    "provenance": "declared",
                    "source_ref": ref,
                    "attrs_json": dumps({}),
                }
            )
            edges.append(
                {
                    "src_id": d["name"],
                    "dst_id": f"{d['name']}.{c['name']}",
                    "kind": "has_column",
                    "provenance": "declared",
                    "source_ref": ref,
                }
            )
    lh.sync("oracle:", edges, ents)
    return lh
