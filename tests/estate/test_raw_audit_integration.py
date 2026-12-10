"""Integration: load raw Olist into a throwaway database; DQ2 to DQ6 pass and catch planted defects.

Needs Docker (the `warehouse` service) and raw/olist. Run with `make test-integration`.
"""

from __future__ import annotations

import copy
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from estate.checks.data_audit import run_audit
from estate.load.raw import load_all
from estate.pii.inject import inject_all
from tools.config import load_config, warehouse_dsn

pytestmark = pytest.mark.docker
TEST_DB = "estate_test"
GATES = ["DQ2", "DQ3", "DQ4", "DQ5", "DQ6", "DQ11"]
SELLER = "seller_id = '3442f8959a84dea7ee197c632cb2df15'"  # campinas, SP


@pytest.fixture(scope="module")
def cfg() -> Iterator[dict[str, Any]]:
    base = load_config()
    try:
        admin = psycopg.connect(warehouse_dsn(base), autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("warehouse not reachable (docker compose up -d warehouse)")
    admin.execute(f"drop database if exists {TEST_DB}")
    admin.execute(f"create database {TEST_DB}")
    test_cfg = copy.deepcopy(base)
    test_cfg["warehouse"]["dbname"] = TEST_DB
    load_all(test_cfg)
    inject_all(test_cfg)
    yield test_cfg
    admin.execute(f"drop database if exists {TEST_DB} with (force)")
    admin.close()


def statuses(cfg: dict[str, Any], gates: list[str]) -> dict[str, tuple[str, list[str]]]:
    return {g["gate"]: (g["status"], g["problems"]) for g in run_audit(cfg, gates)["gates"]}


def execute(cfg: dict[str, Any], q: str) -> None:
    with psycopg.connect(warehouse_dsn(cfg), autocommit=True) as conn:
        conn.execute(q)


def test_fresh_load_passes(cfg: dict[str, Any]) -> None:
    result = statuses(cfg, GATES)
    assert all(s == "pass" for s, _ in result.values()), result


@pytest.mark.parametrize(
    ("gate", "plant", "undo", "expected"),
    [
        pytest.param(
            "DQ2",
            f"update raw.sellers set seller_city = seller_city || 'x' where {SELLER}",
            f"update raw.sellers set seller_city = left(seller_city, -1) where {SELLER}",
            "warehouse records differ from the source file",
            id="value-changed",
        ),
        pytest.param(
            "DQ3",
            f"update raw.sellers set seller_state = null where {SELLER}",
            f"update raw.sellers set seller_state = 'SP' where {SELLER}",
            "raw.sellers.seller_state: null rate",
            id="unexpected-null",
        ),
        pytest.param(
            "DQ4",
            f"insert into raw.sellers select * from raw.sellers where {SELLER}",
            f"delete from raw.sellers where ctid = (select max(ctid) from raw.sellers where {SELLER})",
            "raw.sellers key ['seller_id']: 1 duplicate groups",
            id="duplicate-key",
        ),
        pytest.param(
            "DQ5",
            "insert into raw.order_payments values ('no-such-order', '1', 'boleto', '1', '1.00')",
            "delete from raw.order_payments where order_id = 'no-such-order'",
            "raw.order_payments.order_id -> raw.orders.order_id: 1 orphans",
            id="orphan",
        ),
        pytest.param(
            "DQ6",
            "insert into raw.order_payments values ('no-such-order', '1', 'crypto', '1', '99999.00')",
            "delete from raw.order_payments where order_id = 'no-such-order'",
            "outside 0.00..13664.08",
            id="out-of-range-and-bad-category",
        ),
        pytest.param(
            "DQ2",
            f"update pii.seller_contacts set contact_phone = contact_phone || '0' where {SELLER}",
            f"update pii.seller_contacts set contact_phone = left(contact_phone, -1) where {SELLER}",
            "pii.seller_contacts: table content does not match its last injection log entry",
            id="pii-value-edited",
        ),
        pytest.param(
            "DQ11",
            f"update pii.seller_contacts set contact_phone = contact_phone || '0' where {SELLER}",
            f"update pii.seller_contacts set contact_phone = left(contact_phone, -1) where {SELLER}",
            "pii.seller_contacts in the warehouse differs from a fresh generation",
            id="pii-not-reproducible",
        ),
        pytest.param(
            "DQ4",
            "alter table pii.seller_contacts drop constraint seller_contacts_pkey;"
            f" insert into pii.seller_contacts select * from pii.seller_contacts where {SELLER}",
            f"delete from pii.seller_contacts where ctid = (select max(ctid) from pii.seller_contacts where {SELLER});"
            " alter table pii.seller_contacts add primary key (seller_id)",
            "DQ4 pii.seller_contacts.seller_id: 1 duplicate values",
            id="pii-duplicate",
        ),
        pytest.param(
            "DQ5",
            "insert into pii.seller_contacts values ('no-such-seller', 'x', 'x@example.com', '1', 'x')",
            "delete from pii.seller_contacts where seller_id = 'no-such-seller'",
            "DQ5 pii.seller_contacts: 0 source ids without a row, 1 rows without a source id",
            id="pii-orphan-row",
        ),
    ],
)
def test_planted_defect_is_caught(cfg: dict[str, Any], gate: str, plant: str, undo: str, expected: str) -> None:
    execute(cfg, plant)
    try:
        status, problems = statuses(cfg, [gate])[gate]
    finally:
        execute(cfg, undo)
    assert status == "fail"
    assert any(expected in p for p in problems), problems
    assert statuses(cfg, [gate])[gate][0] == "pass", "undo did not restore the table"
