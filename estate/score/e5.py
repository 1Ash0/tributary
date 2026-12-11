"""E5 scorer, propagation part: tags propagated over each lineage arm vs truth `pii` + `propagates_to`.

    python -m estate.score.e5      # refuses unless E5 is registered (rule 8)

Arms (preregistration + amendment 2): truth lineage | parsed-sql | extracted-ol | parsed-sql with C9 drop_edge
x15 (seed 20261211). Each arm propagates the declared seeds over that arm's lineage alone. Unit = (column, tag).
Scored in the scoring process only (rule 6). Writes results/e5/<time>_<commit>.json (rule 3).
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from estate.score.e1 import preregistration_problem
from estate.score.e3 import prf
from governance.propagation import declared_policy, declared_seeds, propagate
from harness.faults.synthetic import copy_lakehouse, inject
from lakehouse.store import Lakehouse
from tools.config import ROOT, git_state

PREREG = ROOT / "docs" / "experiments" / "E5_governance_under_lineage_error.md"
MANIFEST = ROOT / "truth" / "manifest.json"
RECIPE, N_FAULTS, FAULT_SEED = "drop_edge", 15, 20261211
FAULT: dict[str, Any] = {"recipe": RECIPE, "n": N_FAULTS, "seed": FAULT_SEED}
Edge = tuple[str, str, str, str]


def truth_tags(manifest: dict[str, Any]) -> set[tuple[str, str]]:
    out = set()
    for p in manifest["pii"]:
        for col in [p["column"], *p.get("propagates_to", [])]:
            out.add((col, f"pii:{p['kind']}"))
    return out


def score(tags: set[tuple[str, str]], truth: set[tuple[str, str]]) -> dict[str, Any]:
    tp, fp, fn = len(tags & truth), len(tags - truth), len(truth - tags)
    return {**prf(tp, fp, fn), "tp": tp, "fp": fp, "fn": fn, "missed": sorted(truth - tags), "extra": sorted(tags - truth)}


def lineage(lh: Lakehouse, provenance: str) -> list[Edge]:
    return [
        (e["src_id"], e["dst_id"], e["transform_type"], e["provenance"])
        for e in lh.current_edges()
        if e["kind"] == "lineage_column" and e["provenance"] == provenance
    ]


def propagated(edges: list[Edge]) -> set[tuple[str, str]]:
    return {(t.column, t.tag) for t in propagate(declared_seeds(), edges, declared_policy())}


def main() -> int:
    problem = preregistration_problem(PREREG)
    if problem:
        print(f"E5 score: REFUSED, rule 8: {problem}", file=sys.stderr)
        return 2
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    truth = truth_tags(manifest)
    lh = Lakehouse.open()
    arms: dict[str, list[Edge]] = {
        "truth": [(e["src"], e["dst"], e["type"], "truth") for e in manifest["column_edges"]],
        "parsed-sql": lineage(lh, "parsed-sql"),
        "extracted-ol": lineage(lh, "extracted-ol"),
    }
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:  # Windows keeps the catalog locked
        faulted = copy_lakehouse(ROOT / "datasets" / "lakehouse", Path(tmp) / "lh")
        injected = inject(faulted, RECIPE, N_FAULTS, FAULT_SEED)
        arms["parsed-sql+drop_edge"] = lineage(faulted, "parsed-sql")
    state = git_state(require=True)
    result = {
        "experiment": "E5",
        "part": "propagation (H1, H2); H3 not run (no E5 agent harness)",
        **state,
        "tier": manifest["tier"],
        "manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        "fault": FAULT | {"injected": [{"target": i.target, "detail": i.detail} for i in injected]},
        "arms": {name: {"lineage_edges": len(edges), **score(propagated(edges), truth)} for name, edges in arms.items()},
    }
    out = ROOT / "results" / "e5" / f"{datetime.now(UTC):%Y%m%dT%H%M%S}_{state['commit'][:7]}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1, default=str) + "\n", encoding="utf-8")
    for name, r in result["arms"].items():
        print(f"{name:22} edges={r['lineage_edges']:4} P={r['precision']} R={r['recall']} F1={r['f1']}")
    print(f"wrote {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
