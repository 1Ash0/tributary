"""Review queue (CLI): a human turns `agent-suggested` observations into `human-approved` decisions.

    python -m agents.review list [--kind pii_classification]
    python -m agents.review decide OBS_ID approve|reject --reviewer NAME [--note TEXT]

A decision is a new observation (append-only) with provenance `human-approved`, linked to the suggestion by
`obs_id`; a rejection is a human-approved fact whose body says `status: rejected`. Agents must not call this.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from typing import Any

from lakehouse.store import Lakehouse, stable_id


def pending(lh: Lakehouse, kind: str | None = None) -> list[dict[str, Any]]:
    obs = lh.arrow("observations").to_pylist()
    decided = {json.loads(o["body_json"]).get("decides") for o in obs if o["provenance"] == "human-approved"}
    return [
        o for o in obs if o["provenance"] == "agent-suggested" and o["obs_id"] not in decided and kind in (None, o["kind"])
    ]


def decide(lh: Lakehouse, obs_id: str, decision: str, reviewer: str, note: str = "") -> dict[str, Any]:
    if decision not in ("approve", "reject"):
        raise ValueError("decision must be approve or reject")
    if not reviewer.strip():
        raise ValueError("a reviewer name is required")
    target = next((o for o in pending(lh) if o["obs_id"] == obs_id), None)
    if target is None:
        raise ValueError(f"{obs_id} is not a pending suggestion")
    ts = datetime.now(UTC)
    body = json.loads(target["body_json"]) | {
        "status": "approved" if decision == "approve" else "rejected",
        "decides": obs_id,
        "reviewer": reviewer,
        "note": note,
    }
    row = target | {
        "obs_id": stable_id("review", obs_id, ts.isoformat()),
        "agent_id": f"human:{reviewer}",
        "body_json": json.dumps(body, sort_keys=True),
        "recorded_at": ts,
        "provenance": "human-approved",
    }
    lh.append("observations", [row])
    return row


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("list")
    ls.add_argument("--kind")
    d = sub.add_parser("decide")
    d.add_argument("obs_id")
    d.add_argument("decision", choices=["approve", "reject"])
    d.add_argument("--reviewer", required=True)
    d.add_argument("--note", default="")
    args = ap.parse_args(argv)
    lh = Lakehouse.open()
    if args.cmd == "list":
        for o in pending(lh, args.kind):
            print(o["obs_id"], o["kind"], o["entity_id"], o["body_json"][:120])
    else:
        print(decide(lh, args.obs_id, args.decision, args.reviewer, args.note)["obs_id"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
