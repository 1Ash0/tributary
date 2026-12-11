"""E1 lineage accuracy scorer for OpenLineage capture (EXPERIMENTS.md E1; provenance label `extracted-ol`).

    python -m estate.score.e1 --run results/runs/<stamp>.json      # `make score`

Refuses to produce numbers unless docs/experiments/E1_lineage_accuracy.md exists, is committed, and says `Status: registered`
(rule 8). Truth is the T2 manifest; agents never run here, but this process does read truth/ (it is the scorer).

Per task (Airflow job `<dag>.<task>`):
  truth table edges  = manifest table_edges whose dst is one of the task's declared outputs
  truth column edges = manifest column_edges whose dst dataset is one of the task's declared outputs
  captured table edges  = every (input dataset, output dataset) pair of the task's COMPLETE events
  captured column edges = every (inputField, output field) pair of the columnLineage facets
Metrics: precision, recall, F1 (micro over edges) at table and column level, per task, per coverage tag and
overall; over-approximation rate (false edges / captured edges); transformation-type agreement on matched
column edges where the event states a type. CIs: bootstrap over tasks (tasks are the sampling unit).
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from estate.generator.manifest import build_manifest
from harness.stats import percentile_interval
from tools.config import ROOT, git_state

PREREG = ROOT / "docs" / "experiments" / "E1_lineage_accuracy.md"
PG_NAMESPACE_PREFIX = "postgres://"
DB_PREFIX = "estate."
FILE_ROOTS = ("/opt/tributary/", "/srv/")
# OpenLineage transformation subtypes -> DATA.md §3.2 types (direct) or indirect types.
OL_TYPES = {
    "IDENTITY": "identity",
    "TRANSFORMATION": "transformation",
    "AGGREGATION": "aggregation",
    "JOIN": "join",
    "FILTER": "filter",
    "GROUP_BY": "group_by",
    "WINDOW": "window",
    "CONDITIONAL": "conditional",
}

Edge = tuple[str, str]


@dataclass
class Captured:
    tables: set[Edge] = field(default_factory=set)
    columns: dict[Edge, set[str]] = field(default_factory=lambda: defaultdict(set))  # edge -> stated types


@dataclass
class Counts:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    def add(self, other: Counts) -> None:
        self.tp += other.tp
        self.fp += other.fp
        self.fn += other.fn

    def metrics(self) -> dict[str, float | int | None]:
        p = self.tp / (self.tp + self.fp) if self.tp + self.fp else None
        r = self.tp / (self.tp + self.fn) if self.tp + self.fn else None
        f1 = (
            2 * p * r / (p + r)
            if p is not None and r is not None and p + r
            else (0.0 if p is not None or r is not None else None)
        )
        over = self.fp / (self.tp + self.fp) if self.tp + self.fp else None
        return {
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
            "precision": p,
            "recall": r,
            "f1": f1,
            "over_approximation": over,
        }


# --------------------------------------------------------------------------- normalisation


def dataset_name(namespace: str, name: str) -> str | None:
    """Manifest name for an OpenLineage dataset, or None if it is outside the Estate."""
    if namespace.startswith(PG_NAMESPACE_PREFIX):
        return name.removeprefix(DB_PREFIX) if name.startswith(DB_PREFIX) else None
    if namespace.startswith("file"):
        for root in FILE_ROOTS:
            if name.startswith(root):
                rel = name.removeprefix(root)
                return "file:" + ("raw/olist/" + rel.removeprefix("raw/olist/") if rel.startswith("raw/olist/") else rel)
        return "file:" + name.lstrip("/")
    return None


def read_events(path: Path, first_line: int, last_line: int) -> list[dict[str, Any]]:
    """Events from lines first_line+1 .. last_line (a run record's before/after counts)."""
    out = []
    with path.open("r", encoding="utf-8") as f:
        for i, line in enumerate(f, start=1):
            if first_line < i <= last_line and line.strip():
                out.append(json.loads(line))
    return out


def capture(events: Iterable[dict[str, Any]]) -> dict[str, Captured]:
    by_job: dict[str, Captured] = defaultdict(Captured)
    for e in events:
        if e.get("eventType") != "COMPLETE":
            continue
        job = e["job"]["name"]
        c = by_job[job]
        ins = [n for i in e.get("inputs", []) if (n := dataset_name(i["namespace"], i["name"]))]
        outs = [(n, o) for o in e.get("outputs", []) if (n := dataset_name(o["namespace"], o["name"]))]
        c.tables |= {(i, n) for i in ins for n, _ in outs}
        for n, o in outs:
            fields = o.get("facets", {}).get("columnLineage", {}).get("fields", {})
            for dst_col, spec in fields.items():
                for f in spec.get("inputFields", []):
                    src = dataset_name(f["namespace"], f["name"])
                    if src is None:
                        continue
                    types = {OL_TYPES.get(t.get("subtype", ""), "") for t in f.get("transformations", [])} - {""}
                    c.columns[(f"{src}.{f['field']}", f"{n}.{dst_col}")] |= types
    return by_job


# --------------------------------------------------------------------------- truth and scoring


def truth_for(manifest: dict[str, Any]) -> dict[str, tuple[set[Edge], dict[Edge, str]]]:
    out = {}
    for t in manifest["tasks"]:
        outs = set(t["outputs"])
        tables = {(e["src"], e["dst"]) for e in manifest["table_edges"] if e["dst"] in outs}
        cols = {(e["src"], e["dst"]): e["type"] for e in manifest["column_edges"] if e["dst"].rsplit(".", 1)[0] in outs}
        out[t["id"]] = (tables, cols)
    return out


def compare(truth: Iterable[Edge], got: Iterable[Edge]) -> Counts:
    t, g = set(truth), set(got)
    return Counts(len(t & g), len(g - t), len(t - g))


def score(manifest: dict[str, Any], captured: dict[str, Captured], coverage: dict[str, str]) -> dict[str, Any]:
    per_task: dict[str, Any] = {}
    truth = truth_for(manifest)
    for task_id, (t_tables, t_cols) in sorted(truth.items()):
        c = captured.get(task_id, Captured())
        tab, col = compare(t_tables, c.tables), compare(t_cols, c.columns)
        typed = [(t_cols[e], c.columns[e]) for e in set(t_cols) & set(c.columns) if c.columns[e]]
        per_task[task_id] = {
            "coverage_tag": coverage.get(task_id),
            "table": tab,
            "column": col,
            "types_stated": len(typed),
            "types_agree": sum(1 for want, got in typed if want in got),
            "captured_job_seen": task_id in captured,
        }
    return per_task


def aggregate(per_task: dict[str, Any], tasks: Iterable[str]) -> dict[str, Any]:
    tab, col = Counts(), Counts()
    for t in tasks:
        tab.add(per_task[t]["table"])
        col.add(per_task[t]["column"])
    return {"table": tab.metrics(), "column": col.metrics()}


def bootstrap_f1(per_task: dict[str, Any], level: str, n: int, seed: int) -> tuple[float | None, float | None]:
    """95% percentile CI for micro F1, resampling tasks with replacement."""
    rng = random.Random(seed)
    ids = sorted(per_task)
    if not ids:
        return None, None
    vals = []
    for _ in range(n):
        c = Counts()
        for t in (rng.choice(ids) for _ in ids):
            c.add(per_task[t][level])
        f1 = c.metrics()["f1"]
        if f1 is not None:
            vals.append(float(f1))
    if not vals:
        return None, None
    vals.sort()
    return percentile_interval(vals)


# --------------------------------------------------------------------------- prereg gate and CLI


def preregistration_problem(path: Path = PREREG) -> str | None:
    """None if the preregistration exists, says `Status: registered`, and is committed unchanged; else why not."""
    try:
        rel = path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return f"{path} is outside the repository"
    if not path.exists():
        return f"{rel} does not exist"
    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()]
    if "Status: registered" not in lines:  # the whole line, so a sentence quoting it does not count
        return f"{rel} is not marked 'Status: registered' (it is a draft)"
    tracked = subprocess.run(["git", "ls-files", "--error-unmatch", rel], cwd=ROOT, capture_output=True, check=False)
    changed = subprocess.run(["git", "status", "--porcelain", rel], cwd=ROOT, capture_output=True, text=True, check=False)
    if tracked.returncode or changed.stdout.strip():
        return f"{rel} is not committed as is"
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=Path, help="run record from make run (default: newest in results/runs)")
    args = ap.parse_args(argv)
    problem = preregistration_problem()
    if problem:
        print(f"REFUSED: E1 is not preregistered: {problem} (CLAUDE.md rule 8)")
        return 1
    prereg = yaml.safe_load(PREREG.read_text(encoding="utf-8").split("```yaml", 1)[1].split("```", 1)[0])
    run_path = args.run or max((ROOT / "results" / "runs").glob("*.json"))
    run = json.loads(run_path.read_text(encoding="utf-8"))
    events = read_events(ROOT / run["events_file"], run["event_lines_before"], run["event_lines_after"])
    manifest = build_manifest(ROOT / "estate" / "spec")
    spec = yaml.safe_load((ROOT / "estate" / "spec" / "pipelines.yaml").read_text(encoding="utf-8"))
    coverage = {f"{d['id']}.{t['id']}": t["ol_coverage"] for d in spec["dags"] for t in d["tasks"]}
    per_task = score(manifest, capture(events), coverage)
    by_tag: dict[str, list[str]] = defaultdict(list)
    for t, r in per_task.items():
        by_tag[r["coverage_tag"]].append(t)
    state = git_state(require=True)
    result = {
        "experiment": "E1",
        "source": "extracted-ol",
        "tier": manifest["tier"],
        "commit": state["commit"],
        "dirty": state["dirty"],
        "manifest_sha256": manifest["content_sha256"],
        "data_version": manifest["data_version"],
        "run_record": str(run_path.resolve().relative_to(ROOT.resolve())),
        "seed": prereg["seed"],
        "model": None,
        "overall": aggregate(per_task, per_task),
        "ci95_f1": {
            lvl: bootstrap_f1(per_task, lvl, prereg["bootstrap_resamples"], prereg["seed"]) for lvl in ("table", "column")
        },
        "by_coverage_tag": {tag: aggregate(per_task, ts) for tag, ts in sorted(by_tag.items())},
        "per_task": {t: r | {"table": r["table"].metrics(), "column": r["column"].metrics()} for t, r in per_task.items()},
    }
    out = ROOT / "results" / "e1" / f"{datetime.now(UTC):%Y%m%dT%H%M%S}_{state['commit'][:7]}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1, default=str) + "\n", encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
