"""C8: policy -> execute -> audit -> lineage -> span, cross-linked; denied calls leave the same trail."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from context_mcp.service import ContextService, Denied
from governance.policy import Subject
from lakehouse.store import Lakehouse

T0 = datetime(2026, 12, 1, tzinfo=UTC)


@pytest.fixture
def setup(tmp_path: Path) -> tuple[Lakehouse, InMemorySpanExporter, TracerProvider]:
    lh = Lakehouse.open(tmp_path / "lh")
    lh.append_facts(
        edges=[
            {
                "src_id": "stg.c.email",
                "dst_id": "mart.d.email",
                "kind": "lineage_column",
                "transform_type": "identity",
                "provenance": "parsed-sql",
                "source_ref": "t",
            },
            {
                "src_id": "mart.d.email",
                "dst_id": "classification:pii:email",
                "kind": "tagged_as",
                "provenance": "parsed-sql",
                "source_ref": "t",
            },
        ],
        entities=[
            {
                "kind": "term",
                "qualified_name": "GMV",
                "attrs_json": json.dumps({"definition": "d"}),
                "provenance": "declared",
                "source_ref": "t",
            }
        ],
        recorded_at=T0,
    )
    exp = InMemorySpanExporter()
    tp = TracerProvider()
    tp.add_span_processor(SimpleSpanProcessor(exp))
    return lh, exp, tp


def svc(setup: tuple[Lakehouse, InMemorySpanExporter, TracerProvider], subject: Subject) -> ContextService:
    lh, _, tp = setup
    return ContextService(lh, "postgresql://unused", subject, tracer=tp.get_tracer("t"))


def test_allowed_call_is_audited_traced_and_lineage_recorded(
    setup: tuple[Lakehouse, InMemorySpanExporter, TracerProvider],
) -> None:
    lh, exp, _ = setup
    s = svc(setup, Subject("agent-1", "analyst"))
    assert [r["node"] for r in s.get_lineage("stg.c.email")] == ["mart.d.email"]
    assert s.get_classifications("mart.d.email") == ["pii:email"]
    assert (s.get_definition("gmv") or {})["definition"] == "d"
    audit = lh.arrow("access_log").to_pylist()
    span = next(sp for sp in exp.get_finished_spans() if (sp.attributes or {})["gen_ai.tool.name"] == "get_lineage")
    attrs = span.attributes or {}
    assert attrs["gen_ai.agent.id"] == "agent-1"
    first = next(r for r in audit if r["otel_span_id"] == f"{span.context.span_id:016x}")
    assert first["decision"] == "allow" and first["tool"] == "get_lineage"
    assert first["lineage_run_id"] == attrs["openlineage.run.id"]
    raw = [json.loads(r["payload_json"]) for r in lh.arrow("raw_events").to_pylist()]
    ev = next(e for e in raw if e["run"]["runId"] == first["lineage_run_id"])
    assert ev["job"]["name"] == "agent-1.get_lineage" and ev["eventType"] == "COMPLETE"
    accessed = [e for e in lh.current_edges() if e["kind"] == "accessed_by"]
    assert {(e["src_id"], e["dst_id"], e["provenance"]) for e in accessed} >= {("stg.c.email", "agent:agent-1", "runtime")}
    assert s.lh.lineage("stg.c.email", kinds=["accessed_by"])[0]["node"] == "agent:agent-1"


def test_denied_call_leaves_trail_and_runs_nothing(setup: tuple[Lakehouse, InMemorySpanExporter, TracerProvider]) -> None:
    lh, exp, _ = setup
    s = svc(setup, Subject("agent-2", "enrichment"))
    ran: list[int] = []
    with pytest.raises(Denied):
        s.guarded("run_readonly_sql", "read_data", ["mart.d.email"], lambda: ran.append(1))
    assert not ran
    row = lh.arrow("access_log").to_pylist()[0]
    assert row["decision"] == "deny"
    assert json.loads(lh.arrow("raw_events").to_pylist()[0]["payload_json"])["eventType"] == "FAIL"
    assert (exp.get_finished_spans()[0].attributes or {})["tributary.policy.decision"] == "deny"
    assert not [e for e in lh.current_edges() if e["kind"] == "accessed_by"]


def test_pii_read_needs_clearance(setup: tuple[Lakehouse, InMemorySpanExporter, TracerProvider]) -> None:
    analyst = svc(setup, Subject("a", "analyst"))
    with pytest.raises(Denied, match=r"mart\.d\.email"):
        analyst.guarded("run_readonly_sql", "read_data", ["mart.d.email"], lambda: None)
    cleared = svc(setup, Subject("b", "analyst", frozenset({"pii"})))
    assert cleared.guarded("run_readonly_sql", "read_data", ["mart.d.email"], lambda: "ok") == "ok"


def test_readonly_sql_rejects_non_select_statements() -> None:
    import pytest

    from context_mcp.service import ContextService

    svc = ContextService.__new__(ContextService)
    svc._schema = {}
    for q in [
        "select 1; drop table x",
        "insert into a select 1",
        "with x as (select 1) delete from a",
        "create table t as select 1",
    ]:
        with pytest.raises(ValueError, match="exactly one SELECT"):
            svc.run_readonly_sql(q)


def test_audit_rows_go_to_the_audit_lakehouse_not_the_one_agents_read(tmp_path: Path) -> None:
    from context_mcp.service import ContextService

    lh = Lakehouse.open(tmp_path / "read")
    audit = Lakehouse.open(tmp_path / "audit")
    svc = ContextService(lh, "postgresql://unused", Subject("a1", "analyst", frozenset()), audit_lh=audit)
    assert svc.sink is audit
