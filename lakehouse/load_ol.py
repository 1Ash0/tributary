"""Load captured OpenLineage events: every line unchanged into raw_events (rule 4), and the lineage they declare
as `extracted-ol` facts (table edges from inputs to outputs, column edges from the columnLineage facet).

    python -m lakehouse.load_ol [--events FILE] [--root DIR]

Idempotent: raw lines already stored (by sha256) are skipped; facts go through Lakehouse.sync.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from lakehouse.naming import column_id, dataset_id
from lakehouse.store import Lakehouse
from tools.config import ROOT

EVENTS = ROOT / "datasets" / "events" / "openlineage.jsonl"
SOURCE = "ol:"


def parse_time(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def facts(events: list[tuple[int, dict[str, Any]]], ref: str) -> list[dict[str, Any]]:
    """Edges declared by COMPLETE events; one fact per key (the latest event wins its source_ref)."""
    out: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for line, ev in events:
        if ev.get("eventType") != "COMPLETE":
            continue
        src_ref = f"{SOURCE}{ref}:{line}"
        ins = [dataset_id(d["name"], d["namespace"]) for d in ev.get("inputs", [])]
        for d in ev.get("outputs", []):
            dst = dataset_id(d["name"], d["namespace"])
            for i in ins:
                out[(i, dst, "lineage_table", "")] = {"src_id": i, "dst_id": dst, "kind": "lineage_table"} | {
                    "source_ref": src_ref
                }
            fields = d.get("facets", {}).get("columnLineage", {}).get("fields", {})
            for col, spec in fields.items():
                for f in spec.get("inputFields", []):
                    src = column_id(dataset_id(f["name"], f["namespace"]), f["field"])
                    t = (f.get("transformations") or [{}])[0]
                    ttype = (t.get("subtype") or t.get("type") or spec.get("transformationType") or "").lower() or None
                    out[(src, column_id(dst, col), "lineage_column", ttype or "")] = {
                        "src_id": src,
                        "dst_id": column_id(dst, col),
                        "kind": "lineage_column",
                        "transform_type": ttype,
                        "source_ref": src_ref,
                    }
    return [v | {"provenance": "extracted-ol"} for v in out.values()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--events", default=str(EVENTS))
    ap.add_argument("--root", default=None)
    args = ap.parse_args(argv)
    path = Path(args.events)
    lh = Lakehouse.open(Path(args.root) if args.root else None)
    seen = {r["sha256"] for r in lh.arrow("raw_events").select(["sha256"]).to_pylist()}
    raw, parsed = [], []
    for n, text in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not text.strip():
            continue
        ev = json.loads(text)
        parsed.append((n, ev))
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        raw.append(
            {
                "ingest_id": digest[:24],
                "received_at": parse_time(ev["eventTime"]),
                "producer": ev.get("producer"),
                "event_type": ev.get("eventType"),
                "run_id": ev.get("run", {}).get("runId"),
                "payload_json": text,
                "sha256": digest,
                "source_ref": f"{path.name}:{n}",
            }
        )
    lh.append("raw_events", raw)
    print({"raw_added": len(raw)} | lh.sync(SOURCE, facts(parsed, path.name)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
