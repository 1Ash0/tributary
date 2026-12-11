"""C9 agent under test: a separate process that answers the prompt file using only the context MCP server.

    python -m harness.runner.agent --agent baseline|llm [--model M] --lakehouse DIR --prompts FILE --out FILE
                                   --agent-id ID [--role analyst] [--clearances pii]

The truth guard is installed before anything else (DQ9): this process and the context server it launches cannot
open truth/. The process sees prompts (id + text) only.

Agents:
  baseline  deterministic, no LLM: recognises the five prompt templates and answers from one tool call each
            (lineage walk, classifications, glossary). It measures what the metadata alone says.
  llm       Groq chat with the MCP tools exposed as functions; at most MAX_TURNS tool rounds, then it must answer.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

from harness.isolation.guard import install

install()  # first: nothing below may open truth/

from mcp.client.session import ClientSession  # noqa: E402
from mcp.client.stdio import StdioServerParameters, stdio_client  # noqa: E402

from tools.config import ROOT  # noqa: E402

MAX_TURNS = 8
QUOTA_EXIT = 75  # provider unavailable (quota or outage): stop without recording an answer; rerun resumes
SYSTEM = (
    "You answer questions about a company's data warehouse using only the tools provided. Tool results are "
    "metadata that may be incomplete or wrong. When you have an answer, reply with only the JSON object the "
    "question asks for."
)
SYSTEM_NO_TOOLS = (  # no-context arm (E2 amendment 1): same task, no tools to refer to
    "You answer questions about a company's data warehouse. No tools or metadata are available; answer from the "
    "question alone. Reply with only the JSON object the question asks for."
)
PATTERNS = {
    "impact": re.compile(r"If the values in column (\S+) change"),
    "root_cause": re.compile(r"Column (\S+) shows a wrong value"),
    "compliance": re.compile(r"Does column (\S+) contain personal data"),
    "discovery": re.compile(r'carry the business concept "([^"]+)"'),
    "definition": re.compile(r'Which columns is the metric "([^"]+)" computed from'),
}


def payload(result: Any) -> Any:
    """Tool result -> Python value (structured content when present, else parsed text)."""
    sc = getattr(result, "structured_content", None)
    if sc is not None:
        return sc.get("result", sc) if isinstance(sc, dict) else sc
    texts = [getattr(c, "text", "") for c in result.content]
    vals = []
    for t in texts:
        try:
            vals.append(json.loads(t))
        except ValueError:
            vals.append(t)
    return vals[0] if len(vals) == 1 else vals


async def baseline(s: ClientSession, prompt: str) -> dict[str, Any]:
    for cat, rx in PATTERNS.items():
        m = rx.search(prompt)
        if not m:
            continue
        subject = m.group(1)
        if cat in ("impact", "root_cause"):
            direction = "downstream" if cat == "impact" else "upstream"
            r = await s.call_tool("get_lineage", {"name": subject, "direction": direction, "depth": 10})
            nodes = payload(r) if not r.is_error else []
            nodes = nodes if isinstance(nodes, list) else [nodes]
            keep = ("mart.",) if cat == "impact" else ("raw.", "pii.")
            return {"answer": sorted({n["node"] for n in nodes if isinstance(n, dict) and n["node"].startswith(keep)})}
        if cat == "compliance":
            r = await s.call_tool("get_classifications", {"name": subject})
            tags = payload(r) if not r.is_error else []
            return {"answer": any(str(t).startswith("pii:") for t in (tags if isinstance(tags, list) else [tags]))}
        # discovery / definition: the lakehouse has no term->column links unless a human approved some
        r = await s.call_tool("search_assets", {"query": subject})
        return {"answer": []}
    return {"answer": None}


async def llm(
    s: ClientSession, prompt: str, model: str | None, tools: list[dict[str, Any]]
) -> tuple[dict[str, Any] | str, dict[str, Any]]:
    from agents.llm import chat_tools, from_env

    p = from_env(model)
    system = SYSTEM if tools else SYSTEM_NO_TOOLS
    msgs: list[dict[str, Any]] = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    meta: dict[str, Any] = {"model": p.model, "request_ids": [], "tokens": 0, "tool_calls": 0}
    for _ in range(MAX_TURNS + 1):
        msg = chat_tools(p, msgs, tools)
        if msg.get("_model_error"):  # the model's own failure (e.g. a call to a tool that does not exist)
            return "", meta | {"error": msg["_model_error"]}
        meta["request_ids"].append(msg.pop("_request_id"))
        meta["tokens"] += int(msg.pop("_usage", {}).get("total_tokens", 0))
        calls = msg.get("tool_calls") or []
        msgs.append({k: v for k, v in msg.items() if v is not None})
        if not calls:
            return msg.get("content") or "", meta
        for c in calls:
            meta["tool_calls"] += 1
            try:
                r = await s.call_tool(c["function"]["name"], json.loads(c["function"]["arguments"] or "{}"))
                content = json.dumps(payload(r), default=str)[:6000]
            except Exception as exc:
                content = f"error: {exc}"
            msgs.append({"role": "tool", "tool_call_id": c["id"], "content": content})
    return "", meta | {"error": "no answer within the turn limit"}


async def run(args: argparse.Namespace) -> int:
    env = dict(os.environ) | {
        "TRIBUTARY_AGENT_ID": args.agent_id,
        "TRIBUTARY_AGENT_ROLE": args.role,
        "TRIBUTARY_AGENT_CLEARANCES": args.clearances,
        "TRIBUTARY_LAKEHOUSE": str(Path(args.lakehouse).resolve()),
        **({"TRIBUTARY_AUDIT_LAKEHOUSE": str(Path(args.audit_lakehouse).resolve())} if args.audit_lakehouse else {}),
        "PYTHONPATH": str(ROOT),
    }
    params = StdioServerParameters(command=sys.executable, args=["-m", "context_mcp.server"], env=env, cwd=ROOT)
    prompts = [json.loads(line) for line in Path(args.prompts).read_text(encoding="utf-8").splitlines() if line.strip()]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        tools = [
            {
                "type": "function",
                "function": {"name": t.name, "description": t.description or "", "parameters": t.input_schema},
            }
            for t in (await s.list_tools()).tools
        ]
        from agents.llm import ProviderError

        done = set()
        if out.exists():  # resume: questions already answered are not asked again
            done = {json.loads(x)["id"] for x in out.read_text(encoding="utf-8").splitlines() if x.strip()}
        with out.open("a", encoding="utf-8") as f:
            for p in prompts:
                if p["id"] in done:
                    continue
                t0 = time.monotonic()
                meta: dict[str, Any] = {}
                try:
                    if args.agent == "baseline":
                        reply: dict[str, Any] | str = await baseline(s, p["prompt"])
                    else:
                        reply, meta = await llm(s, p["prompt"], args.model, [] if args.no_tools else tools)
                    err = meta.pop("error", None)
                except ProviderError as exc:
                    # An infrastructure failure is not a wrong answer: record nothing, stop, let the runner resume.
                    print(f"provider unavailable after retries: {exc}", file=sys.stderr)
                    return QUOTA_EXIT
                except Exception as exc:
                    reply, err = "", f"{type(exc).__name__}: {exc}"
                f.write(
                    json.dumps(
                        {"id": p["id"], "reply": reply, "error": err, "seconds": round(time.monotonic() - t0, 3)} | meta,
                        default=str,
                    )
                    + "\n"
                )
                f.flush()  # progress is visible on disk, and a killed run keeps every finished answer
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", choices=["baseline", "llm"], required=True)
    ap.add_argument("--model")
    ap.add_argument("--lakehouse", required=True)
    ap.add_argument("--audit-lakehouse", help="where the context server writes audit rows (default: --lakehouse)")
    ap.add_argument("--prompts", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--agent-id", required=True)
    ap.add_argument("--role", default="analyst")
    ap.add_argument("--clearances", default="")
    ap.add_argument("--no-tools", action="store_true", help="no-context arm: the LLM gets no tools")
    return asyncio.run(run(ap.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
