from __future__ import annotations

from governance.policy import Subject, decide, load_policy
from governance.propagation import Tag, declared_policy, declared_seeds, propagate

CARRY = frozenset({"identity", "transformation", "conditional", "window", "join"})


def test_propagation_stops_at_aggregation_and_records_path() -> None:
    seeds = [Tag("pii.c.email", "pii:email", ("pii.c.email",), "declared")]
    edges = [
        ("pii.c.email", "stg.c.email", "identity", "parsed-sql"),
        ("stg.c.email", "mart.d.email", "transformation", "extracted-ol"),
        ("stg.c.email", "mart.k.n", "aggregation", "parsed-sql"),
    ]
    got = {t.column: t for t in propagate(seeds, edges, CARRY)}
    assert set(got) == {"pii.c.email", "stg.c.email", "mart.d.email"}
    assert got["mart.d.email"].path == ("pii.c.email", "stg.c.email", "mart.d.email")
    assert got["stg.c.email"].provenance == "parsed-sql"


def test_propagation_terminates_on_cycles() -> None:
    seeds = [Tag("a", "pii:x", ("a",), "declared")]
    assert [t.column for t in propagate(seeds, [("a", "b", "identity", "p"), ("b", "a", "identity", "p")], CARRY)] == [
        "a",
        "b",
    ]


def test_declared_spec() -> None:
    cols = {t.column for t in declared_seeds()}
    assert "pii.customer_contacts.email" in cols and "pii.seller_contacts.company_name" not in cols
    assert "aggregation" not in declared_policy()


def test_policy() -> None:
    rules = load_policy()
    analyst = Subject("a1", "analyst")
    cleared = Subject("a2", "analyst", frozenset({"pii"}))
    pii = frozenset({"pii:email"})
    assert not decide(analyst, "read_data", pii, rules).allow
    assert decide(analyst, "read_data", pii, rules).rule_ids == ("deny-pii-without-clearance",)
    assert decide(cleared, "read_data", pii, rules).allow
    assert decide(analyst, "read_data", frozenset(), rules).allow
    assert decide(analyst, "get_lineage", pii, rules).allow
    assert not decide(Subject("e", "enrichment"), "read_data", frozenset(), rules).allow
    assert not decide(analyst, "drop_table", frozenset(), rules).allow
