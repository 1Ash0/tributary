"""C8 context MCP server (stdio). One server process per agent; the agent's identity is fixed at launch.

    TRIBUTARY_AGENT_ID=a1 TRIBUTARY_AGENT_ROLE=analyst [TRIBUTARY_AGENT_CLEARANCES=pii] python -m context_mcp.server

Traces go to results/traces/<agent>.jsonl (one span per line). The process is given no path to truth/ (rule 6;
DQ9 tests the harness side).
"""

from __future__ import annotations

import functools
import os
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult

from context_mcp.service import ContextService, Denied
from governance.policy import Subject
from harness.isolation.guard import agent_dsn, ensure_agent_role, install
from lakehouse.store import Lakehouse
from tools.config import ROOT, load_config, warehouse_dsn


class JsonlExporter(SpanExporter):
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        with self.path.open("a", encoding="utf-8") as f:
            for s in spans:
                f.write(s.to_json(indent=None) + "\n")
        return SpanExportResult.SUCCESS


def subject_from_env() -> Subject:
    clear = os.environ.get("TRIBUTARY_AGENT_CLEARANCES", "")
    return Subject(
        os.environ.get("TRIBUTARY_AGENT_ID", "anonymous"),
        os.environ.get("TRIBUTARY_AGENT_ROLE", "none"),
        frozenset(c for c in clear.split(",") if c),
    )


def explained(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Policy denials and refused input reach the client as a readable tool error, not a generic failure."""

    @functools.wraps(fn)
    def wrapper(*a: Any, **k: Any) -> Any:
        try:
            return fn(*a, **k)
        except (Denied, ValueError) as exc:
            raise ToolError(str(exc)) from exc

    return wrapper


def build(service: ContextService) -> MCPServer:
    app: MCPServer = MCPServer(
        "tributary-context", instructions="Metadata about the Tributary Estate. Every call is audited."
    )

    @app.tool()
    @explained
    def search_assets(query: str, limit: int = 20) -> list[dict[str, Any]]:
        """Find datasets, columns and glossary terms whose name or attributes contain `query`."""
        return service.search_assets(query, limit)

    @app.tool()
    @explained
    def get_asset(name: str) -> dict[str, Any]:
        """Facts about one dataset or column (schema, lineage edges, provenance of each fact)."""
        return service.get_asset(name)

    @app.tool()
    @explained
    def get_lineage(name: str, direction: str = "downstream", depth: int = 5) -> list[dict[str, Any]]:
        """Columns/datasets reachable from `name` (downstream or upstream), with hops and provenance."""
        return service.get_lineage(name, direction, depth)

    @app.tool()
    @explained
    def get_definition(term: str) -> dict[str, Any] | None:
        """The declared glossary definition of a business term."""
        return service.get_definition(term)

    @app.tool()
    @explained
    def get_classifications(name: str) -> list[str]:
        """Classification tags (for example pii:email) on a column."""
        return service.get_classifications(name)

    @app.tool()
    @explained
    def run_readonly_sql(query: str) -> dict[str, Any]:
        """Run one SELECT against the warehouse (read-only, 5 s timeout, at most 200 rows). Policy-checked per column."""
        return service.run_readonly_sql(query)

    @app.tool()
    @explained
    def record_observation(entity: str, kind: str, text: str, confidence: float) -> str:
        """Record something you noticed about an asset (stored as agent-suggested, reviewed by a human)."""
        return service.record_observation(entity, kind, text, confidence)

    return app


def main() -> None:
    admin = warehouse_dsn(load_config())
    ensure_agent_role(admin)  # before the guard: needs the admin role, reads no truth
    install()  # from here on this process cannot open truth/ (DQ9)
    subject = subject_from_env()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(JsonlExporter(ROOT / "results" / "traces" / f"{subject.id}.jsonl")))
    trace.set_tracer_provider(provider)
    root = os.environ.get("TRIBUTARY_LAKEHOUSE")  # experiment arms point the server at their own lakehouse copy
    lh = Lakehouse.open(Path(root) if root else None)
    audit_root = os.environ.get("TRIBUTARY_AUDIT_LAKEHOUSE")  # experiment arms: audit rows stay in the bundle
    audit = Lakehouse.open(Path(audit_root)) if audit_root else None
    svc = ContextService(lh, agent_dsn(admin), subject, tracer=provider.get_tracer("tributary.context_mcp"), audit_lh=audit)
    build(svc).run("stdio")


if __name__ == "__main__":
    main()
