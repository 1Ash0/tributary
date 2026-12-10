"""Offline pieces of slice 4: task SQL splitting, builder ordering, manifest closures, perturbation modes."""

from __future__ import annotations

from pathlib import Path

import pytest

from estate.checks.perturbation import Builder, closures, modes, reach, topo_sort
from estate.generator.manifest import build_manifest
from estate.sql import statements

ROOT = Path(__file__).resolve().parents[2]


def test_task_sql_splits_into_statements() -> None:
    merge = statements("merge_category_daily")
    assert [s.split()[0].lower() for s in merge] == ["create", "delete", "merge"]
    snap = statements("snapshot_kpis")
    assert [s.split()[0].lower() for s in snap] == ["drop", "create", "insert"]
    assert all(";" not in s for s in merge + snap)


def test_splitter_refuses_inline_semicolon(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import estate.sql as mod

    (tmp_path / "bad.sql").write_text("select 1; select 2;\n", encoding="utf-8")
    monkeypatch.setattr(mod, "SQL_DIR", tmp_path)
    with pytest.raises(ValueError, match="semicolon inside"):
        statements("bad")


def test_topo_sort_orders_dependencies_and_rejects_cycles() -> None:
    def noop(_: object) -> None:
        return None

    nodes = {
        "c": Builder("c", {"b"}, noop),
        "b": Builder("b", {"a", "raw.x"}, noop),
        "a": Builder("a", set(), noop),
    }
    assert [b.name for b in topo_sort(nodes)] == ["a", "b", "c"]
    nodes["a"] = Builder("a", {"c"}, noop)
    with pytest.raises(RuntimeError, match="cycle"):
        topo_sort(nodes)


def test_closures_follow_value_and_indirect_edges() -> None:
    m = build_manifest(ROOT / "estate" / "spec")
    value, full = closures(m)
    price = reach(value, "raw.order_items.price")
    assert "mart.monthly_kpis.gmv" in price
    assert "mart.dim_customers.email" not in price
    status_full = reach(full, "raw.orders.order_status")
    assert "mart.customer_orders.orders_count" in status_full  # via the counts_for_gmv filter
    assert reach(value, "raw.orders.order_status") <= status_full


def test_modes_cover_every_rotation() -> None:
    assert modes(None) == ["shift1", "null"]
    assert modes(["a", "b", "c"]) == ["shift1", "shift2", "null"]
