"""E1 scorer on hand-made events (no real run data, no numbers that could be mistaken for results)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from estate.score.e1 import Counts, bootstrap_f1, capture, compare, dataset_name, preregistration_problem, score

PG = "postgres://warehouse:5432"


def event(
    job: str, ins: list[str], outs: list[str], cols: dict[str, list[tuple[str, str, str]]] | None = None
) -> dict[str, Any]:
    def ds(n: str) -> dict[str, Any]:
        d: dict[str, Any] = {"namespace": PG, "name": f"estate.{n}", "facets": {}}
        if cols and n in cols:
            fields: dict[str, Any] = {}
            for dst, src, sub in cols[n]:
                st, sc = src.rsplit(".", 1)
                fields.setdefault(dst, {"inputFields": []})["inputFields"].append(
                    {
                        "namespace": PG,
                        "name": f"estate.{st}",
                        "field": sc,
                        "transformations": [{"type": "DIRECT", "subtype": sub}] if sub else [],
                    }
                )
            d["facets"]["columnLineage"] = {"fields": fields}
        return d

    return {"eventType": "COMPLETE", "job": {"name": job}, "inputs": [ds(i) for i in ins], "outputs": [ds(o) for o in outs]}


MANIFEST = {
    "tasks": [
        {"id": "d.a", "outputs": ["mart.x"]},
        {"id": "d.b", "outputs": ["mart.y"]},
    ],
    "table_edges": [
        {"src": "stg.s", "dst": "mart.x"},
        {"src": "stg.t", "dst": "mart.x"},
        {"src": "mart.x", "dst": "mart.y"},
    ],
    "column_edges": [
        {"src": "stg.s.v", "dst": "mart.x.v", "type": "identity"},
        {"src": "stg.t.w", "dst": "mart.x.w", "type": "aggregation"},
    ],
}


def test_dataset_names() -> None:
    assert dataset_name(PG, "estate.raw.orders") == "raw.orders"
    assert dataset_name(PG, "other.raw.orders") is None
    assert dataset_name("file", "/opt/tributary/raw/olist/a.csv") == "file:raw/olist/a.csv"
    assert dataset_name("kafka://x", "t") is None


def test_counts_metrics() -> None:
    m = compare({("a", "b"), ("c", "d")}, {("a", "b"), ("e", "f")}).metrics()
    assert (m["tp"], m["fp"], m["fn"]) == (1, 1, 1)
    assert m["precision"] == m["recall"] == m["f1"] == m["over_approximation"] == 0.5
    assert Counts().metrics()["f1"] is None


def test_score_against_truth() -> None:
    events = [
        event("d.a", ["stg.s", "stg.t"], ["mart.x"], {"mart.x": [("v", "stg.s.v", "IDENTITY"), ("w", "stg.s.v", "")]}),
        {"eventType": "START", "job": {"name": "d.b"}, "inputs": [], "outputs": []},
    ]
    r = score(MANIFEST, capture(events), {"d.a": "sql", "d.b": "python"})
    a, b = r["d.a"], r["d.b"]
    assert a["table"].metrics()["f1"] == 1.0
    assert (a["column"].tp, a["column"].fp, a["column"].fn) == (1, 1, 1)
    assert (a["types_stated"], a["types_agree"]) == (1, 1)
    assert (b["table"].tp, b["table"].fn, b["captured_job_seen"]) == (0, 1, False)  # START events are ignored


def test_bootstrap_is_seeded() -> None:
    r = score(MANIFEST, capture([event("d.a", ["stg.s"], ["mart.x"])]), {})
    assert bootstrap_f1(r, "table", 200, 7) == bootstrap_f1(r, "table", 200, 7)


def test_refuses_without_registered_prereg(tmp_path: Path) -> None:
    assert preregistration_problem(tmp_path / "E1_lineage_accuracy.md") is not None


def test_quoted_status_in_a_draft_does_not_register() -> None:
    from tools.config import ROOT

    d = ROOT / "results" / "tmp_tests"
    d.mkdir(parents=True, exist_ok=True)
    p = d / "E1_quoted_status.md"
    p.write_text("Status: DRAFT\nChange the line above to `Status: registered` and commit it.\n", encoding="utf-8")
    try:
        assert "draft" in (preregistration_problem(p) or "")
    finally:
        p.unlink()


def test_registered_prereg_is_accepted_once_committed() -> None:
    from tools.config import ROOT

    problem = preregistration_problem(ROOT / "docs" / "experiments" / "E1_lineage_accuracy.md")
    assert problem is None or "committed" in problem
