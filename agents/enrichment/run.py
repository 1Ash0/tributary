"""Run an enrichment agent and append its suggestions to the lakehouse.

    python -m agents.enrichment.run --agent pii --backend rules     # offline, rule baseline
    python -m agents.enrichment.run --agent pii --backend groq [--model M] [--limit N]

Writes observations with provenance `agent-suggested` and a run record under results/enrichment/.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime

from agents.enrichment import agents as ag
from agents.llm import Provider, from_env
from lakehouse.store import Lakehouse
from tools.config import ROOT, load_config, warehouse_dsn


def provider(backend: str, model: str | None) -> Provider:
    if backend == "rules":
        return ag.RULE_BASELINE
    return from_env(model)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", choices=["pii", "descriptions", "links"], required=True)
    ap.add_argument("--backend", choices=["rules", "groq"], required=True)
    ap.add_argument("--model")
    ap.add_argument("--limit", type=int)
    args = ap.parse_args(argv)
    if args.backend == "rules" and args.agent != "pii":
        ap.error("the rule baseline exists for the pii agent only")
    p = provider(args.backend, args.model)
    lh = Lakehouse.open()
    ts = datetime.now(UTC)
    cols = ag.columns_from_lakehouse(lh)[: args.limit]
    if args.agent == "links":
        terms = [
            (e["qualified_name"], json.loads(e["attrs_json"])["definition"])
            for e in lh.current_entities()
            if e["kind"] == "term"
        ]
        rows = ag.run_links(p, terms[: args.limit], [c for c, _ in ag.columns_from_lakehouse(lh)], ts)
    else:
        sampled = ag.with_samples(warehouse_dsn(load_config()), cols)
        rows = (ag.run_pii if args.agent == "pii" else ag.run_descriptions)(p, sampled, ts)
    lh.append("observations", rows)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    out = ROOT / "results" / "enrichment" / f"{ts:%Y%m%dT%H%M%SZ}_{args.agent}_{p.name}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(
            {
                "agent": args.agent,
                "provider": p.name,
                "model": p.model,
                "commit": commit,
                "recorded_at": ts.isoformat(),
                "observations": len(rows),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"{len(rows)} suggestions from {p.name}/{p.model}; run record {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
