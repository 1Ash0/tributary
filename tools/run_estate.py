"""`make run`: run the Estate's Dags on Airflow in Docker and capture OpenLineage events (M1 slice 5, ADR-018).

Steps: start the warehouse, create the `airflow` metadata database, start Airflow, wait until every Dag in
estate/spec/pipelines.yaml is parsed with no import errors, unpause them, trigger estate_ingest, and wait
for one finished run of every Dag (the rest follow by Asset events). Writes results/runs/<stamp>.json with
each Dag's run state, the event file's line count before and after, and the commit. Exit 1 on any failure.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from typing import Any

import yaml

from tools.config import ROOT

EVENTS = ROOT / "datasets" / "events" / "openlineage.jsonl"
TIMEOUT_S = 3600
# Dags that wait on a human (approval) are reported, not required to succeed (ADR-018).
HUMAN_DAGS: set[str] = set()  # the approval Dag resolves to Reject after 5 min, so it must finish too


def sh(*args: str, check: bool = True) -> str:
    r = subprocess.run(list(args), capture_output=True, text=True, cwd=ROOT, check=False)
    if check and r.returncode:
        raise RuntimeError(f"{' '.join(args[:6])} failed: {(r.stdout + r.stderr)[-2000:]}")
    return r.stdout


def airflow(*args: str, check: bool = True) -> str:
    return sh("docker", "compose", "exec", "-T", "airflow", "airflow", *args, check=check)


def dag_ids() -> list[str]:
    spec = yaml.safe_load((ROOT / "estate" / "spec" / "pipelines.yaml").read_text(encoding="utf-8"))
    return [d["id"] for d in spec["dags"]]


def event_lines() -> int:
    if not EVENTS.exists():
        return 0
    with EVENTS.open("rb") as f:
        return sum(1 for _ in f)


def wait_for_dags(expected: list[str]) -> None:
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        errors = airflow("dags", "list-import-errors", "-o", "json", check=False).strip()
        listed = airflow("dags", "list", "-o", "json", check=False).strip()
        try:
            errs = json.loads(errors) if errors.startswith("[") else []
            found = {d["dag_id"] for d in json.loads(listed)} if listed.startswith("[") else set()
        except json.JSONDecodeError:
            errs, found = [], set()
        if errs:
            raise RuntimeError(f"Dag import errors: {json.dumps(errs)[:2000]}")
        if set(expected) <= found:
            return
        time.sleep(5)
    raise RuntimeError(f"Dags not all parsed within 10 minutes: expected {expected}")


def runs(dag_id: str) -> list[dict[str, Any]]:
    out = airflow("dags", "list-runs", dag_id, "-o", "json", check=False).strip()
    return json.loads(out) if out.startswith("[") else []


def main() -> int:
    started = datetime.now(UTC)
    before = event_lines()
    sh("docker", "compose", "up", "-d", "--wait", "warehouse")
    exists = sh(
        "docker",
        "compose",
        "exec",
        "-T",
        "warehouse",
        "psql",
        "-U",
        "estate",
        "-d",
        "estate",
        "-Atc",
        "select 1 from pg_database where datname = 'airflow'",
    ).strip()
    if not exists:
        sh("docker", "compose", "exec", "-T", "warehouse", "createdb", "-U", "estate", "airflow")
    sh("docker", "compose", "up", "-d", "airflow")
    expected = dag_ids()
    wait_for_dags(expected)
    for d in expected:
        airflow("dags", "unpause", d)
    airflow("dags", "trigger", "estate_ingest")
    deadline = time.monotonic() + TIMEOUT_S
    states: dict[str, str] = {}
    while time.monotonic() < deadline:
        for d in expected:
            latest = [r for r in runs(d) if (r.get("start_date") or "") >= started.isoformat()[:19]]
            states[d] = latest[0]["state"] if latest else "not-started"
        done = all(s in ("success", "failed") or (d in HUMAN_DAGS and s != "not-started") for d, s in states.items())
        if done or any(s == "failed" for s in states.values()):
            break
        time.sleep(15)
    after = event_lines()
    commit = sh("git", "rev-parse", "HEAD", check=False).strip()
    dirty = bool(sh("git", "status", "--porcelain", check=False).strip())
    record = {
        "started": started.isoformat(),
        "finished": datetime.now(UTC).isoformat(),
        "commit": commit,
        "dirty": dirty,
        "dag_states": states,
        "event_lines_before": before,
        "event_lines_after": after,
        "events_file": str(EVENTS.relative_to(ROOT)),
    }
    out = ROOT / "results" / "runs" / f"{started:%Y%m%dT%H%M%S}_{commit[:7]}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    for d, s in states.items():
        print(f"{s:12} {d}")
    print(f"events    {after - before} new OpenLineage events -> {record['events_file']}")
    print(f"record    {out.relative_to(ROOT)}")
    ok = all(s == "success" or (d in HUMAN_DAGS and s in ("running", "success", "queued")) for d, s in states.items())
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
