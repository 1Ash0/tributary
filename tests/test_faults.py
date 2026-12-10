from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from harness.faults.synthetic import copy_lakehouse, inject
from lakehouse.store import Lakehouse

T0 = datetime(2026, 12, 1, tzinfo=UTC)


def seed_lakehouse(root: Path) -> Lakehouse:
    lh = Lakehouse.open(root)
    edges = [
        {"src_id": f"stg.t{i}", "dst_id": f"stg.t{i}.c", "kind": "has_column", "provenance": "crawled", "source_ref": "s"}
        for i in range(6)
    ]
    edges += [
        {
            "src_id": f"stg.t{i}.c",
            "dst_id": f"stg.t{i + 1}.c",
            "kind": "lineage_column",
            "transform_type": "identity",
            "provenance": "parsed-sql",
            "source_ref": "s",
        }
        for i in range(5)
    ]
    edges += [
        {
            "src_id": "stg.t0.c",
            "dst_id": "classification:pii:email",
            "kind": "tagged_as",
            "provenance": "declared",
            "source_ref": "s",
        }
    ]
    lh.append_facts(edges=edges, recorded_at=T0)
    return lh


def test_faults_hit_only_the_copy(tmp_path: Path) -> None:
    orig = seed_lakehouse(tmp_path / "orig")
    before = len(orig.arrow("edges"))
    cp = copy_lakehouse(tmp_path / "orig", tmp_path / "copy")
    t1 = T0 + timedelta(1)
    assert len(inject(cp, "drop_edge", 2, seed=1, at=t1)) == 2
    assert len(inject(cp, "drop_tag", 1, seed=1, at=t1)) == 1
    assert len(inject(cp, "false_edge", 1, seed=1, at=t1)) == 1
    assert len(Lakehouse.open(tmp_path / "orig").arrow("edges")) == before
    later = t1 + timedelta(1)
    assert sum(e["kind"] == "lineage_column" for e in cp.current_edges(later)) == 5 - 2 + 1
    assert not [e for e in cp.current_edges(later) if e["kind"] == "tagged_as"]
    assert sum(e["kind"] == "lineage_column" for e in orig.current_edges(later)) == 5


def test_injection_is_seeded(tmp_path: Path) -> None:
    seed_lakehouse(tmp_path / "o")
    a = inject(copy_lakehouse(tmp_path / "o", tmp_path / "a"), "wrong_type", 2, seed=7, at=T0 + timedelta(1))
    b = inject(copy_lakehouse(tmp_path / "o", tmp_path / "b"), "wrong_type", 2, seed=7, at=T0 + timedelta(1))
    assert a == b


def test_copy_is_independent(tmp_path: Path) -> None:
    seed_lakehouse(tmp_path / "o")
    cp = copy_lakehouse(tmp_path / "o", tmp_path / "c")
    data = [p for p in (tmp_path / "c").rglob("*.parquet")]
    assert data and all(tmp_path / "c" in p.parents for p in data)
    assert len(cp.arrow("edges")) == len(Lakehouse.open(tmp_path / "o").arrow("edges"))
