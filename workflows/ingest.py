"""C5 ingestion workflow: crawl -> parse -> ingest into the lakehouse, durable and idempotent.

    python -m workflows.ingest [--run-id ID]      # resumes ID if it was interrupted

Steps: `ingest_sql` (crawl the schema, run C3 over the Estate SQL, Lakehouse.sync; idempotent),
then `ingest_openlineage` (raw events by sha256 plus sync). Reads no truth/.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from typing import Any

from lakehouse import load_estate, load_ol
from workflows.durable import Workflow


def ingest_sql(_: dict[str, Any]) -> str:
    load_estate.main([])
    return "ok"


def ingest_openlineage(_: dict[str, Any]) -> str:
    load_ol.main([])
    return "ok"


WORKFLOW = Workflow("ingest", [("ingest_sql", ingest_sql), ("ingest_openlineage", ingest_openlineage)])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", default=datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"))
    args = ap.parse_args(argv)
    WORKFLOW.run(args.run_id)
    for row in WORKFLOW.status(args.run_id):
        print(*row)
    return 0


if __name__ == "__main__":
    sys.exit(main())
