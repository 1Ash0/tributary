"""E5 scorer, propagation part: classification tags in the lakehouse vs truth `pii` + `propagates_to`.

    python -m estate.score.e5      # refuses unless E5 is registered (rule 8)

Arms are the lineage source the propagation ran over (one `tagged_as` provenance each, plus `declared` seeds).
Unit = (column, tag kind). Scored in the scoring process only (rule 6).
"""

from __future__ import annotations

import json
import sys
from typing import Any

from estate.score.e1 import preregistration_problem
from estate.score.e3 import prf
from lakehouse.store import Lakehouse
from tools.config import ROOT

PREREG = ROOT / "docs" / "experiments" / "E5_governance_under_lineage_error.md"


def truth_tags(manifest: dict[str, Any]) -> set[tuple[str, str]]:
    out = set()
    for p in manifest["pii"]:
        for col in [p["column"], *p.get("propagates_to", [])]:
            out.add((col, f"pii:{p['kind']}"))
    return out


def score(tags: set[tuple[str, str]], truth: set[tuple[str, str]]) -> dict[str, Any]:
    tp, fp, fn = len(tags & truth), len(tags - truth), len(truth - tags)
    return {**prf(tp, fp, fn), "tp": tp, "fp": fp, "fn": fn, "missed": sorted(truth - tags), "extra": sorted(tags - truth)}


def main() -> int:
    problem = preregistration_problem(PREREG)
    if problem:
        print(f"E5 score: REFUSED, rule 8: {problem}", file=sys.stderr)
        return 2
    manifest = json.loads((ROOT / "truth" / "manifest.json").read_text(encoding="utf-8"))
    edges = [e for e in Lakehouse.open().current_edges() if e["kind"] == "tagged_as"]
    tags = {(e["src_id"], e["dst_id"].removeprefix("classification:")) for e in edges}
    print(json.dumps({"propagation": score(tags, truth_tags(manifest)), "tier": manifest["tier"]}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
