"""Derived-layer DQ3 to DQ6: the declaration matches the spec offline; against Docker each check passes on the
warehouse and fails when the declaration is wrong."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml

from estate.checks.derived_quality import declaration_problems, load, models
from tools.config import ROOT

SPEC = ROOT / "estate" / "spec"


def test_declaration_matches_the_spec() -> None:
    assert declaration_problems(load(), models(SPEC)) == []


def test_declaration_problems_catch_each_mistake() -> None:
    decl, spec = load(), models(SPEC)
    bad = copy.deepcopy(decl)
    del bad["tables"]["stg.sellers"]
    bad["tables"]["stg.nowhere"] = {"rows": 1}
    bad["tables"]["mart.fct_orders"]["nulls"]["no_such_column"] = 3
    del bad["tables"]["mart.monthly_kpis"]["rows"]
    bad["tables"]["stg.orders"]["rules"][3].pop("why")
    bad["foreign_keys"].append({"child": "mart.fct_orders.nope", "parent": "mart.dim_customers.customer_id"})
    bad["reconcile"].append({"name": "lonely", "queries": ["select 1"]})
    found = "\n".join(declaration_problems(bad, spec))
    for expected in (
        "stg.sellers is in the spec but not declared",
        "stg.nowhere is declared but not in the spec",
        "mart.fct_orders.no_such_column",
        "mart.monthly_kpis: no row count declared",
        "pins 166 exceptions without a reason",
        "foreign key child mart.fct_orders.nope",
        "reconcile group 'lonely' needs at least two queries",
    ):
        assert expected in found


def test_append_only_tables_may_omit_rows() -> None:
    decl = load()
    assert "rows" not in decl["tables"]["ops.row_count_log"]
    assert models(SPEC)["ops.row_count_log"]["materialized"] == "append_only"


# --------------------------------------------------------------------------- against the warehouse (Docker)


def run_gate(tmp_path: Path, decl: dict[str, Any], gate_name: str) -> list[str]:
    import psycopg

    from estate.checks.derived_quality import gate
    from tools.config import load_config, warehouse_dsn

    path = tmp_path / "derived.yaml"
    path.write_text(yaml.safe_dump(decl), encoding="utf-8")
    with psycopg.connect(warehouse_dsn(load_config())) as conn:
        conn.read_only = True
        problems, _ = gate(conn, SPEC, gate_name, path)
    return problems


@pytest.mark.docker
@pytest.mark.parametrize("gate_name", ["DQ3", "DQ4", "DQ5", "DQ6"])
def test_every_section_passes_on_the_warehouse(tmp_path: Path, gate_name: str) -> None:
    assert run_gate(tmp_path, load(), gate_name) == []


@pytest.mark.docker
def test_wrong_declarations_fail(tmp_path: Path) -> None:
    decl = load()
    d = copy.deepcopy(decl)
    d["tables"]["mart.fct_orders"]["nulls"]["payment_total"] = 0
    assert run_gate(tmp_path, d, "DQ3") == ["mart.fct_orders.payment_total: 1 nulls, declared 0"]

    d = copy.deepcopy(decl)
    d["tables"]["mart.fct_orders"]["rows"] = 99440
    d["tables"]["stg.orders"]["rules"][3]["allowed"] = 165
    problems = run_gate(tmp_path, d, "DQ6")
    assert "mart.fct_orders: 99441 rows, declared 99440" in problems
    assert "stg.orders: 166 rows break 'delivered_carrier_ts >= purchase_ts', 165 allowed" in problems

    d = copy.deepcopy(decl)
    d["reconcile"][0]["queries"].append("select sum(payment_total) from mart.fct_orders where counts_for_gmv = 1")
    assert any(p.startswith("GMV is the same total") for p in run_gate(tmp_path, d, "DQ6"))

    d = copy.deepcopy(decl)
    d["foreign_keys"] = [{"child": "mart.customer_orders.customer_unique_id", "parent": "mart.fct_orders.customer_id"}]
    assert run_gate(tmp_path, d, "DQ5") == [
        "mart.customer_orders.customer_unique_id -> mart.fct_orders.customer_id: 94990 orphan rows"
    ]
