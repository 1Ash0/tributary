"""C8 acceptance smoke: an external MCP client (stdio) asks questions; its own access must then appear in the
lineage graph as `accessed_by` edges, and a PII read without clearance must be denied.

    python -m tools.mcp_smoke
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from typing import Any

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from lakehouse.store import Lakehouse
from tools.config import ROOT

AGENT = "smoke-agent"


def text(result: Any) -> str:
    return " ".join(getattr(c, "text", "") for c in result.content)


async def ask() -> dict[str, Any]:
    env = dict(os.environ) | {"TRIBUTARY_AGENT_ID": AGENT, "TRIBUTARY_AGENT_ROLE": "analyst", "PYTHONPATH": str(ROOT)}
    params = StdioServerParameters(command=sys.executable, args=["-m", "context_mcp.server"], env=env, cwd=ROOT)
    async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        tools = sorted(t.name for t in (await s.list_tools()).tools)
        lineage = await s.call_tool("get_lineage", {"name": "raw.order_items.price", "depth": 3})
        sql_ok = await s.call_tool("run_readonly_sql", {"query": "select count(*) as n from mart.monthly_kpis"})
        sql_pii = await s.call_tool("run_readonly_sql", {"query": "select email from mart.dim_customers limit 1"})
        return {
            "tools": tools,
            "lineage": text(lineage)[:200],
            "sql_ok": text(sql_ok)[:200],
            "pii_denied": bool(sql_pii.is_error) and "denied" in text(sql_pii),
        }


def main() -> int:
    out = asyncio.run(ask())
    edges = [e for e in Lakehouse.open().current_edges() if e["kind"] == "accessed_by" and e["dst_id"] == f"agent:{AGENT}"]
    out["accessed_by_edges"] = sorted({e["src_id"] for e in edges})
    print(json.dumps(out, indent=2))
    ok = (
        out["pii_denied"]
        and {"raw.order_items.price", "mart.monthly_kpis"} <= set(out["accessed_by_edges"])
        and len(out["tools"]) == 7
    )
    print("mcp smoke:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
