"""DQ11 for staging and marts: qualifier stripping and the comparison, offline; the full check against Docker."""

from __future__ import annotations

import pytest

from estate.checks.build_determinism import compare, strip_database
from estate.checks.determinism import COVERS, PENDING


def test_strip_database_drops_only_the_database_part() -> None:
    code = 'select * from "estate"."mart"."fct_orders" o join "estate"."stg"."orders" s using (order_id)'
    assert strip_database(code, "estate") == 'select * from "mart"."fct_orders" o join "stg"."orders" s using (order_id)'


def test_strip_database_leaves_two_part_names_and_other_databases() -> None:
    code = 'select "estate"."col" from "other"."mart"."t", "estate"."x"'
    assert strip_database(code, "estate") == code


def test_compare_passes_when_builds_and_warehouse_agree() -> None:
    h = {"mart.a.x": "1", "mart.a.y": "2", "stg.b.z": "3"}
    assert compare(h, dict(h), dict(h)) == []


def test_compare_reports_unstable_builds_by_table() -> None:
    first = {"mart.a.x": "1", "mart.a.y": "2", "stg.b.z": "3"}
    second = {**first, "mart.a.x": "9", "mart.a.y": "8"}
    assert compare(first, second, dict(first)) == ["mart.a: two builds from the same inputs differ on ['x', 'y']"]


def test_compare_reports_a_stale_warehouse_but_not_twice_for_unstable_columns() -> None:
    first = {"mart.a.x": "1", "stg.b.z": "3"}
    second = {**first, "mart.a.x": "9"}
    live = {"mart.a.x": "7", "stg.b.z": "4"}
    assert compare(first, second, live) == [
        "mart.a: two builds from the same inputs differ on ['x']",
        "stg.b: the warehouse differs from a fresh build on ['z'] (rerun make estate)",
    ]


def test_compare_treats_a_missing_warehouse_column_as_stale() -> None:
    first = {"mart.a.x": "1"}
    stale = "mart.a: the warehouse differs from a fresh build on ['x'] (rerun make estate)"
    assert compare(first, dict(first), {}) == [stale]


def test_dq11_has_nothing_pending() -> None:
    assert "staging and mart tables" in COVERS and "question bank" in COVERS
    assert PENDING == []


@pytest.mark.docker
def test_build_check_passes_on_the_warehouse_and_leaves_no_scratch_database() -> None:
    import psycopg

    from estate.checks.build_determinism import check
    from tools.config import load_config, warehouse_dsn

    cfg = load_config()
    problems, metrics = check(cfg)
    assert problems == []
    assert metrics["derived_tables"] > 0 and metrics["columns_compared"] > 0
    with psycopg.connect(warehouse_dsn(cfg)) as c:
        left = c.execute(b"select 1 from pg_database where datname = %s", (cfg["warehouse"]["scratch_dbname"],)).fetchone()
    assert left is None
