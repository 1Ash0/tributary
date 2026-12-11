"""C4 lakehouse: append-only, provenance enforced, bitemporal projection, lineage walk, search."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from lakehouse.store import Lakehouse

T0 = datetime(2026, 12, 1, tzinfo=UTC)


def edge(src: str, dst: str, prov: str = "parsed-sql") -> dict[str, object]:
    return {"src_id": src, "dst_id": dst, "kind": "lineage_column", "provenance": prov, "source_ref": "test"}


@pytest.fixture
def lh(tmp_path: Path) -> Lakehouse:
    return Lakehouse.open(tmp_path / "lh")


def test_rejects_unknown_provenance_and_kind(lh: Lakehouse) -> None:
    with pytest.raises(ValueError, match="provenance"):
        lh.append_facts(edges=[edge("a", "b", prov="guess")])
    with pytest.raises(ValueError, match="kind"):
        lh.append_facts(edges=[edge("a", "b") | {"kind": "nope"}])


def test_lineage_walk_and_provenance(lh: Lakehouse) -> None:
    lh.append_facts(edges=[edge("a", "b"), edge("b", "c", "extracted-ol"), edge("c", "a")], recorded_at=T0)
    down = lh.lineage("a", as_of=T0 + timedelta(1))
    assert [(r["node"], r["hops"]) for r in down] == [("b", 1), ("c", 2)]  # cycle back to a is cut
    assert lh.lineage("c", "upstream", as_of=T0 + timedelta(1))[0]["node"] == "b"
    only = lh.lineage("a", as_of=T0 + timedelta(1), provenance=["parsed-sql"])
    assert [r["node"] for r in only] == ["b"]


def test_close_is_append_and_as_of_sees_the_past(lh: Lakehouse) -> None:
    lh.append_facts(edges=[edge("a", "b")], recorded_at=T0)
    t1 = T0 + timedelta(days=2)
    assert lh.close_edges([("a", "b", "lineage_column", None, "parsed-sql")], valid_to=t1, recorded_at=t1) == 1
    assert len(lh.arrow("edges")) == 2  # nothing rewritten
    assert lh.lineage("a", as_of=T0 + timedelta(days=1))
    assert not lh.lineage("a", as_of=t1 + timedelta(days=1))


def test_search_and_facts_for(lh: Lakehouse) -> None:
    lh.append_facts(
        edges=[edge("mart.x.gmv", "mart.y.total")],
        entities=[{"kind": "column", "qualified_name": "mart.x.gmv", "provenance": "crawled", "source_ref": "is"}],
        recorded_at=T0,
    )
    later = T0 + timedelta(1)
    assert [r["qualified_name"] for r in lh.search("GMV", as_of=later)] == ["mart.x.gmv"]
    f = lh.facts_for("mart.x.gmv", as_of=later)
    assert len(f["entities"]) == 1 and len(f["edges"]) == 1
    assert lh.search("gmv", as_of=T0 - timedelta(1)) == []


def test_sync_is_idempotent_and_closes_missing(lh: Lakehouse) -> None:
    ab, bc = edge("a", "b") | {"source_ref": "s:1"}, edge("b", "c") | {"source_ref": "s:1"}
    assert lh.sync("s:", [ab, bc], recorded_at=T0)["edges_added"] == 2
    assert lh.sync("s:", [ab, bc], recorded_at=T0 + timedelta(1)) == {"edges_added": 0, "entities_added": 0, "closed": 0}
    r = lh.sync("s:", [ab], recorded_at=T0 + timedelta(2))
    assert r["closed"] == 1
    assert [x["node"] for x in lh.lineage("a", as_of=T0 + timedelta(3))] == ["b"]
    assert [x["node"] for x in lh.lineage("a", as_of=T0 + timedelta(hours=36))] == ["b", "c"]


def test_rejects_facts_without_source_ref(lh: Lakehouse) -> None:
    with pytest.raises(ValueError, match="source_ref"):
        lh.append_facts(edges=[edge("a", "b") | {"source_ref": ""}])


def test_close_in_the_same_instant_wins(lh: Lakehouse) -> None:
    lh.append_facts(edges=[edge("a", "b")], recorded_at=T0)
    lh.close_edges([("a", "b", "lineage_column", None, "parsed-sql")], valid_to=T0, recorded_at=T0)
    assert lh.current_edges(as_of=T0 + timedelta(1)) == []


def test_search_respects_valid_from(lh: Lakehouse) -> None:
    later = T0 + timedelta(days=5)
    lh.append_facts(
        entities=[
            {"kind": "column", "qualified_name": "s.t.c", "provenance": "crawled", "source_ref": "x", "valid_from": later}
        ],
        recorded_at=T0,
    )
    assert lh.search("s.t.c", as_of=T0 + timedelta(1)) == []
    assert lh.search("s.t.c", as_of=later + timedelta(1))
