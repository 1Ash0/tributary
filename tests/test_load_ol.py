from __future__ import annotations

import json
from pathlib import Path

from lakehouse import load_ol
from lakehouse.naming import dataset_id
from lakehouse.store import Lakehouse

NS = "postgres://warehouse:5432"


def event(kind: str, line_cols: bool = True) -> dict[str, object]:
    out: dict[str, object] = {"namespace": NS, "name": "estate.mart.b"}
    if line_cols:
        out["facets"] = {
            "columnLineage": {
                "fields": {
                    "y": {
                        "inputFields": [
                            {
                                "namespace": NS,
                                "name": "estate.stg.a",
                                "field": "x",
                                "transformations": [{"type": "DIRECT", "subtype": "AGGREGATION"}],
                            }
                        ]
                    }
                }
            }
        }
    return {
        "eventType": kind,
        "eventTime": "2026-12-11T00:00:00Z",
        "producer": "p",
        "run": {"runId": "r1"},
        "job": {"name": "j"},
        "inputs": [{"namespace": NS, "name": "estate.stg.a"}],
        "outputs": [out],
    }


def test_naming() -> None:
    assert dataset_id("estate.mart.b", NS) == "mart.b"
    assert dataset_id("orders.csv", "file") == "file/orders.csv"


def test_load_is_lossless_and_idempotent(tmp_path: Path) -> None:
    f = tmp_path / "ol.jsonl"
    lines = [json.dumps(event("START")), json.dumps(event("COMPLETE"))]
    f.write_text("\n".join(lines) + "\n", encoding="utf-8")
    root = tmp_path / "lh"
    load_ol.main(["--events", str(f), "--root", str(root)])
    load_ol.main(["--events", str(f), "--root", str(root)])
    lh = Lakehouse.open(root)
    raw = lh.arrow("raw_events").to_pylist()
    assert [r["payload_json"] for r in raw] == lines
    edges = {(e["src_id"], e["dst_id"], e["kind"], e["transform_type"]) for e in lh.current_edges()}
    assert edges == {("stg.a", "mart.b", "lineage_table", None), ("stg.a.x", "mart.b.y", "lineage_column", "aggregation")}
    assert len(lh.arrow("edges")) == 2
