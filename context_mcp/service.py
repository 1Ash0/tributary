"""C8 context service: the tools agents use, each call policy-checked, audited, lineage-recorded and traced.

Every call:  policy check (C7) -> execute -> audit row (access_log) -> lineage (an OpenLineage-shaped run event in
raw_events plus `accessed_by` edges resource -> agent, provenance `runtime`) -> OpenTelemetry span with GenAI
attributes. The span carries the lineage run id and the audit row carries the trace and span ids, so any one of
them finds the other two (gate G26).

Reads only the lakehouse and the warehouse (read-only transaction). Never truth/ (rule 6).
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, TypeVar

import psycopg
import sqlglot
from opentelemetry import trace
from opentelemetry.trace import Tracer
from sqlglot import exp

from governance.policy import Decision, Subject, decide, load_policy
from lakehouse.store import Lakehouse, dumps, stable_id
from lineage.crawl import crawl_schema
from lineage.engine import Unsupported, analyze

T = TypeVar("T")
PRODUCER = "https://github.com/tributary/context_mcp"
MAX_ROWS = 200
TIMEOUT_MS = 5000


class Denied(PermissionError):
    pass


@dataclass
class ContextService:
    lh: Lakehouse
    dsn: str
    subject: Subject
    rules: list[dict[str, Any]] = field(default_factory=load_policy)
    tracer: Tracer = field(default_factory=lambda: trace.get_tracer("tributary.context_mcp"))
    _schema: dict[str, dict[str, str]] | None = None
    audit_lh: Lakehouse | None = None  # where audit rows, run events and observations go (default: lh)

    @property
    def sink(self) -> Lakehouse:
        """Writes go here. Experiment arms use a per-arm sink so runs never change the lakehouse agents read."""
        return self.audit_lh or self.lh

    # ------------------------------------------------------------------ plumbing

    def tags(self, resource: str) -> frozenset[str]:
        return frozenset(
            e["dst_id"].removeprefix("classification:")
            for e in self.lh.current_edges()
            if e["kind"] == "tagged_as" and e["src_id"] == resource
        )

    def guarded(self, tool: str, action: str, resources: list[str], run: Callable[[], T]) -> T:
        run_id = str(uuid.uuid4())
        with self.tracer.start_as_current_span(f"execute_tool {tool}") as span:
            ctx = span.get_span_context()
            trace_id, span_id = f"{ctx.trace_id:032x}", f"{ctx.span_id:016x}"
            span.set_attribute("gen_ai.operation.name", "execute_tool")
            span.set_attribute("gen_ai.tool.name", tool)
            span.set_attribute("gen_ai.agent.id", self.subject.id)
            span.set_attribute("openlineage.run.id", run_id)
            decisions = {r: decide(self.subject, action, self.tags(r), self.rules) for r in resources or ["*"]}
            allowed = all(d.allow for d in decisions.values())
            span.set_attribute("tributary.policy.decision", "allow" if allowed else "deny")
            self.audit(tool, decisions, trace_id, span_id, run_id)
            if not allowed:
                denied = sorted(r for r, d in decisions.items() if not d.allow)
                self.record_lineage(tool, run_id, resources, "FAIL")
                span.set_status(trace.Status(trace.StatusCode.ERROR, "policy denied"))
                raise Denied(f"{tool}: denied for {', '.join(denied)}")
            try:
                out = run()
            except Exception:
                self.record_lineage(tool, run_id, resources, "FAIL")
                raise
            self.record_lineage(tool, run_id, resources, "COMPLETE")
            return out

    def audit(self, tool: str, decisions: dict[str, Decision], trace_id: str, span_id: str, run_id: str) -> None:
        ts = datetime.now(UTC)
        self.sink.append(
            "access_log",
            [
                {
                    "access_id": stable_id(run_id, r),
                    "agent_id": self.subject.id,
                    "tool": tool,
                    "resource_id": r,
                    "decision": "allow" if d.allow else "deny",
                    "policy_ids": ",".join(d.rule_ids),
                    "otel_trace_id": trace_id,
                    "otel_span_id": span_id,
                    "lineage_run_id": run_id,
                    "ts": ts,
                }
                for r, d in decisions.items()
            ],
        )

    def record_lineage(self, tool: str, run_id: str, resources: list[str], state: str) -> None:
        ts = datetime.now(UTC)
        event = {
            "eventType": state,
            "eventTime": ts.isoformat(),
            "producer": PRODUCER,
            "schemaURL": "https://openlineage.io/spec/2-0-2/OpenLineage.json#/definitions/RunEvent",
            "run": {"runId": run_id},
            "job": {"namespace": "agents", "name": f"{self.subject.id}.{tool}"},
            "inputs": [{"namespace": "tributary", "name": r} for r in resources],
            "outputs": [],
        }
        text = dumps(event)
        digest = stable_id(text)
        self.sink.append(
            "raw_events",
            [
                {
                    "ingest_id": digest,
                    "received_at": ts,
                    "producer": PRODUCER,
                    "event_type": state,
                    "run_id": run_id,
                    "payload_json": text,
                    "sha256": hashlib.sha256(text.encode()).hexdigest(),
                    "source_ref": f"context_mcp:{run_id}",
                }
            ],
        )
        if state == "COMPLETE" and resources:
            self.sink.append_facts(
                edges=[
                    {
                        "src_id": r,
                        "dst_id": f"agent:{self.subject.id}",
                        "kind": "accessed_by",
                        "transform_type": tool,
                        "provenance": "runtime",
                        "source_ref": f"context_mcp:{run_id}",
                        "edge_id": stable_id(run_id, r),
                    }
                    for r in resources
                ],
                recorded_at=ts,
            )

    # ------------------------------------------------------------------ tools

    def search_assets(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        def run() -> list[dict[str, Any]]:
            return [
                {"name": r["qualified_name"], "kind": r["kind"], "provenance": r["provenance"]}
                for r in self.lh.search(query, limit=limit)
            ]

        return self.guarded("search_assets", "search", [], run)

    def get_asset(self, name: str) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            facts = self.lh.facts_for(name)
            return {
                "name": name,
                "entities": [
                    {"kind": e["kind"], "attrs": json.loads(e["attrs_json"]), "provenance": e["provenance"]}
                    for e in facts["entities"]
                ],
                "edges": [
                    {
                        "src": e["src_id"],
                        "dst": e["dst_id"],
                        "kind": e["kind"],
                        "type": e["transform_type"],
                        "provenance": e["provenance"],
                    }
                    for e in facts["edges"]
                    if e["kind"] != "accessed_by"
                ],
            }

        return self.guarded("get_asset", "get_asset", [name], run)

    def get_lineage(self, name: str, direction: str = "downstream", depth: int = 5) -> list[dict[str, Any]]:
        return self.guarded("get_lineage", "get_lineage", [name], lambda: self.lh.lineage(name, direction, depth))

    def get_definition(self, term: str) -> dict[str, Any] | None:
        def run() -> dict[str, Any] | None:
            for e in self.lh.current_entities():
                if e["kind"] == "term" and e["qualified_name"].lower() == term.lower():
                    return {"term": e["qualified_name"], **json.loads(e["attrs_json"]), "provenance": e["provenance"]}
            return None

        return self.guarded("get_definition", "get_definition", [f"term:{term}"], run)

    def get_classifications(self, name: str) -> list[str]:
        return self.guarded("get_classifications", "get_classifications", [name], lambda: sorted(self.tags(name)))

    def run_readonly_sql(self, query: str) -> dict[str, Any]:
        """SELECT only. Every column the query reads (values, filters, joins) is policy-checked first."""
        if self._schema is None:
            self._schema = crawl_schema(self.dsn)
        try:
            parsed = sqlglot.parse(query, read="postgres")
        except Exception as exc:
            raise ValueError(f"run_readonly_sql could not parse the query: {exc}") from exc
        if len([t for t in parsed if t is not None]) != 1 or not isinstance(parsed[0], (exp.Select, exp.SetOperation)):
            raise ValueError("run_readonly_sql accepts exactly one SELECT statement")
        try:
            lin = analyze(query, "__query__", self._schema, catalog="estate")
        except (Unsupported, Exception) as exc:
            raise ValueError(f"run_readonly_sql accepts one SELECT statement: {exc}") from exc
        if lin.warnings:
            raise ValueError(f"run_readonly_sql could not resolve every column: {lin.warnings[:3]}")
        tree = sqlglot.parse_one(query, read="postgres")
        ctes = {c.alias_or_name for c in tree.find_all(exp.CTE)}
        tables = {".".join(p for p in (t.db, t.name) if p) for t in tree.find_all(exp.Table) if t.name not in ctes}
        resources = sorted({e.src for e in lin.edges} | {i.src for i in lin.indirect} | tables)

        def run() -> dict[str, Any]:
            with psycopg.connect(self.dsn) as conn:
                conn.execute("set transaction read only")
                conn.execute(f"set local statement_timeout = {TIMEOUT_MS}")
                cur = conn.execute(query.encode())  # bytes: ad-hoc SQL from the agent, already parsed above
                cols = [d.name for d in cur.description or []]
                rows = cur.fetchmany(MAX_ROWS + 1)
            return {"columns": cols, "rows": [list(map(str, r)) for r in rows[:MAX_ROWS]], "truncated": len(rows) > MAX_ROWS}

        return self.guarded("run_readonly_sql", "read_data", resources, run)

    def record_observation(self, entity: str, kind: str, text: str, confidence: float) -> str:
        def run() -> str:
            ts = datetime.now(UTC)
            obs_id = stable_id(self.subject.id, entity, kind, text, ts.isoformat())
            self.sink.append(
                "observations",
                [
                    {
                        "obs_id": obs_id,
                        "agent_id": self.subject.id,
                        "entity_id": entity,
                        "kind": kind,
                        "body_json": dumps({"text": text, "status": "suggested"}),
                        "confidence": float(confidence),
                        "recorded_at": ts,
                        "provenance": "agent-suggested",
                    }
                ],
            )
            return obs_id

        return self.guarded("record_observation", "record_observation", [entity], run)
