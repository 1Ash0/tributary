"""Export the static playground's data (C10, `make web`).

    python -m tools.export_web [--source DIR] [--out web/public/data]

Scoring-side process: it reads truth/ (the playground shows truth next to captured metadata on purpose), so it never
runs inside an agent process and its output is never served to an agent under test (rule 6).

Licence (ADR-007, Olist CC BY-NC-SA 4.0): the site publishes metadata only. Allowed: dataset, column and task names,
lineage edges, provenance labels, timestamps, aggregate row counts, our own dbt SQL, and scored results. Never exported:
row values from the Estate or the Olist files, the body of any tool result an agent received, injected PII values.
Every value written below is chosen field by field (an allow-list), and tests/test_export_web.py checks the output.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from tools.config import ROOT, git_state

SCHEMAS = ("raw", "stg", "mart", "pii", "ops")
STAGE = {"file": 0, "raw": 1, "pii": 2, "stg": 2, "mart": 3, "ops": 4}


def _latest(paths: list[Path]) -> Path | None:
    return sorted(paths)[-1] if paths else None


def _json(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _rel(p: Path | None, src: Path) -> str | None:
    return p.resolve().relative_to(src.resolve()).as_posix() if p else None


def receipt(d: dict[str, Any], path: Path, src: Path) -> dict[str, Any]:
    """Rule 3: what produced a number."""
    dv = d.get("data_version")
    return {
        "file": _rel(path, src),
        "commit": (d.get("commit") or "")[:12],
        "dirty": d.get("dirty"),
        "data_version": (dv if isinstance(dv, str) else d.get("manifest_sha256") or "")[:12],
        "model": d.get("model"),
        "seed": d.get("seed"),
        "tier": d.get("tier"),
    }


# ----------------------------------------------------------------------------------------------- estate


def estate(src: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    datasets = []
    for d in manifest["datasets"]:
        name = d["name"]
        datasets.append(
            {
                "name": name,
                "schema": name.split(".", 1)[0],
                "built_by": d.get("built_by"),
                "columns": [{"name": c["name"], "type": c.get("type")} for c in d.get("columns", [])],
            }
        )
    files = sorted({e["src"] for e in manifest["table_edges"] if e["src"].startswith("file:")})
    tasks = [{k: t.get(k) for k in ("id", "dag", "operator", "inputs", "outputs", "coverage")} for t in manifest["tasks"]]
    sql = {}
    for p in sorted((src / "estate" / "dbt" / "models").rglob("*.sql")):
        layer = "stg" if p.parent.name == "staging" else "mart"
        sql[f"{layer}.{p.stem}"] = p.read_text(encoding="utf-8")
    return {
        "files": [{"name": f, "rows": None} for f in files],
        "datasets": datasets,
        "table_edges": [{k: e.get(k) for k in ("src", "dst", "via")} for e in manifest["table_edges"]],
        "tasks": tasks,
        "metrics": [{k: m.get(k) for k in ("name", "columns", "decision")} for m in manifest.get("metrics", [])],
        "glossary": [{k: g.get(k) for k in ("term", "definition", "links")} for g in manifest.get("glossary", [])],
        "sql": sql,
        "row_counts": row_counts(src, [d["name"] for d in datasets]),
    }


def row_counts(src: Path, names: list[str]) -> dict[str, int]:
    """Aggregate counts only (a count is not a row). Empty if the warehouse is not running."""
    try:
        import psycopg

        from tools.config import load_config, warehouse_dsn

        out: dict[str, int] = {}
        with psycopg.connect(warehouse_dsn(load_config(src / "tributary.toml")), connect_timeout=5) as c:
            for n in names:
                schema, table = n.split(".", 1)
                if schema in SCHEMAS and re.fullmatch(r"[a-z_][a-z0-9_]*", table):
                    row = c.execute(f'select count(*) from "{schema}"."{table}"').fetchone()
                    out[n] = int(row[0]) if row else 0
        return out
    except Exception:
        return audit_row_counts(src)


def audit_row_counts(src: Path) -> dict[str, int]:
    """Fallback when the warehouse is down: the counts gate DQ6 recorded in the latest full data audit."""
    audits = sorted(p for p in (src / "results" / "data-audit").glob("*.json") if "_partial" not in p.name)
    if not audits:
        return {}
    for g in _json(audits[-1]).get("gates", []):
        if g.get("gate") == "DQ6":
            return {
                k: int(v["rows"])
                for k, v in g.get("metrics", {}).items()
                if isinstance(v, dict) and isinstance(v.get("rows"), int)
            }
    return {}


def run_replay(src: Path) -> dict[str, Any]:
    """Task timings of the latest Airflow run, from its OpenLineage events (START/COMPLETE/FAIL per task)."""
    rec_path = _latest(list((src / "results" / "runs").glob("*.json")))
    if not rec_path:
        return {}
    rec = _json(rec_path)
    lines = (src / rec["events_file"].replace("\\", "/")).read_text(encoding="utf-8").splitlines()
    spans: dict[str, dict[str, Any]] = {}
    for line in lines[rec["event_lines_before"] : rec["event_lines_after"]]:
        e = json.loads(line)
        name = e["job"]["name"]
        if "." not in name:
            continue  # the DAG-level event
        s = spans.setdefault(name, {"task": name, "start": None, "end": None, "state": None, "inputs": [], "outputs": []})
        if e["eventType"] == "START":
            s["start"] = e["eventTime"]
        else:
            s["end"], s["state"] = e["eventTime"], e["eventType"]
            s["inputs"] = sorted({i["name"] for i in e.get("inputs", [])})
            s["outputs"] = sorted({o["name"] for o in e.get("outputs", [])})
    return {
        "started": rec["started"],
        "finished": rec["finished"],
        "commit": rec["commit"][:12],
        "dag_states": rec["dag_states"],
        "spans": sorted(spans.values(), key=lambda s: s["start"] or ""),
        "receipt": {"file": _rel(rec_path, src), "commit": rec["commit"][:12], "dirty": rec["dirty"]},
    }


# ---------------------------------------------------------------------------------------------- lineage


def lineage(manifest: dict[str, Any], lh_edges: list[dict[str, Any]], carries: list[str] | None = None) -> dict[str, Any]:
    truth = [{"src": e["src"], "dst": e["dst"], "type": e["type"]} for e in manifest["column_edges"]]
    indirect = [{"src": e["src"], "dst": e["dst_dataset"], "type": e["type"]} for e in manifest["indirect_edges"]]
    captured: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in lh_edges:
        if e["kind"] in ("lineage_column", "lineage_indirect", "lineage_table"):
            captured[e["provenance"]].append(
                {
                    "src": e["src_id"],
                    "dst": e["dst_id"],
                    "kind": e["kind"],
                    "type": e.get("transform_type"),
                    "source_ref": e.get("source_ref"),
                }
            )
    pii = [
        {"column": p["column"], "kind": p["kind"], "propagates_to": p.get("propagates_to", [])}
        for p in manifest.get("pii", [])
    ]
    out = {"truth": truth, "truth_indirect": indirect, "captured": dict(captured), "pii": pii}
    if carries is not None:  # transformation types that carry a PII tag downstream (estate/spec/pii.yaml)
        out["carries"] = list(carries)
    return out


# ------------------------------------------------------------------------------------------------ facts


def _safe_body(kind: str, body: dict[str, Any]) -> dict[str, Any]:
    """The suggestion's verdict (is_pii/kind, or the linked term and column) and who made it; nothing else."""
    scalar = (str, int, float, bool, type(None))
    out: dict[str, Any] = {k: body[k] for k in ("model", "provider", "status") if k in body and isinstance(body[k], scalar)}
    raw = body.get("value")
    value: dict[str, Any] = raw if isinstance(raw, dict) else {}
    out |= {k: value[k] for k in ("is_pii", "kind", "term", "column") if k in value and isinstance(value[k], scalar)}
    return out


def facts(lh: Any) -> dict[str, Any]:
    """Every fact the lakehouse holds about each column/dataset, with provenance and time (no row data exists here)."""
    by: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in lh.arrow("entities").to_pylist():
        by[e["qualified_name"]].append(
            {
                "t": str(e["recorded_at"]),
                "fact": f"{e['kind']} exists",
                "provenance": e["provenance"],
                "source_ref": e["source_ref"],
            }
        )
    access: Counter[str] = Counter()
    for e in lh.arrow("edges").to_pylist():
        if e["kind"] == "accessed_by":
            access[e["src_id"]] += 1
            continue
        if e["kind"] == "has_column":
            continue
        f = {
            "t": str(e["recorded_at"]),
            "fact": f"{e['kind']}: {e['src_id']} -> {e['dst_id']}",
            "provenance": e["provenance"],
            "confidence": e["confidence"],
            "source_ref": e["source_ref"],
        }
        by[e["dst_id"]].append(f)
        if e["src_id"] != e["dst_id"]:
            by[e["src_id"]].append(f)
    for o in lh.arrow("observations").to_pylist():
        try:
            body = json.loads(o["body_json"] or "{}")
        except ValueError:
            body = {}
        by[o["entity_id"]].append(
            {
                "t": str(o["recorded_at"]),
                "fact": o["kind"],
                "provenance": o["provenance"],
                "confidence": o["confidence"],
                "agent": o["agent_id"],
                "body": _safe_body(o["kind"], body),
            }
        )
    for v in by.values():
        v.sort(key=lambda f: f["t"])
    return {"by_entity": dict(by), "agent_reads": dict(access.most_common())}


def raw_sources(src: Path, refs: set[str]) -> dict[str, Any]:
    """Resolve `ol:` refs to the OpenLineage event they came from, keeping structure, names and lineage facets only."""
    out: dict[str, Any] = {}
    events = (src / "datasets" / "events" / "openlineage.jsonl").read_text(encoding="utf-8").splitlines()
    for ref in sorted(r for r in refs if r and r.startswith("ol:")):
        m = re.search(r":(\d+)$", ref)
        if not m or int(m.group(1)) >= len(events):
            continue
        e = json.loads(events[int(m.group(1))])

        def ds(d: dict[str, Any]) -> dict[str, Any]:
            f = d.get("facets", {})
            keep: dict[str, Any] = {"namespace": d.get("namespace"), "name": d.get("name")}
            if "columnLineage" in f:
                keep["columnLineage"] = f["columnLineage"].get("fields")
            if "schema" in f:
                keep["schema"] = [x.get("name") for x in f["schema"].get("fields", [])]
            return keep

        out[ref] = {
            "eventType": e.get("eventType"),
            "eventTime": e.get("eventTime"),
            "producer": e.get("producer"),
            "job": e.get("job", {}).get("name"),
            "run": e.get("run", {}).get("runId"),
            "facets": sorted(e.get("run", {}).get("facets", {})),
            "inputs": [ds(i) for i in e.get("inputs", [])],
            "outputs": [ds(o) for o in e.get("outputs", [])],
        }
    return out


def ol_sample(src: Path) -> list[dict[str, Any]]:
    """The latest run's OpenLineage events, cut down to valid OpenLineage that holds names, schemas and column
    lineage only: no run facets, no SQL, no statistics. The playground's survey reads it as a worked example."""
    rec_path = _latest(list((src / "results" / "runs").glob("*.json")))
    if not rec_path:
        return []
    rec = _json(rec_path)
    lines = (src / rec["events_file"].replace("\\", "/")).read_text(encoding="utf-8").splitlines()

    def ds(d: dict[str, Any]) -> dict[str, Any]:
        f = d.get("facets", {})
        facets: dict[str, Any] = {}
        if "schema" in f:
            facets["schema"] = {
                "fields": [{"name": x.get("name"), "type": x.get("type")} for x in f["schema"].get("fields", [])]
            }
        if "columnLineage" in f:
            facets["columnLineage"] = {"fields": f["columnLineage"].get("fields", {})}
        return {"namespace": d.get("namespace"), "name": d.get("name"), "facets": facets}

    out = []
    for line in lines[rec["event_lines_before"] : rec["event_lines_after"]]:
        e = json.loads(line)
        out.append(
            {
                "eventType": e.get("eventType"),
                "eventTime": e.get("eventTime"),
                "producer": e.get("producer"),
                "job": {"namespace": e.get("job", {}).get("namespace"), "name": e.get("job", {}).get("name")},
                "run": {"runId": e.get("run", {}).get("runId")},
                "inputs": [ds(i) for i in e.get("inputs", [])],
                "outputs": [ds(o) for o in e.get("outputs", [])],
            }
        )
    return out


def snapshots(lh: Any) -> dict[str, list[str]]:
    out = {}
    for t in ("entities", "edges", "observations", "raw_events"):
        try:
            tab = lh.catalog().load_table(f"tributary.{t}")
            out[t] = [datetime.fromtimestamp(s.timestamp_ms / 1000, UTC).isoformat() for s in tab.snapshots()]
        except Exception:
            out[t] = []
    return out


# ---------------------------------------------------------------------------------------------- results


def results(src: Path) -> dict[str, Any]:
    r = src / "results"
    out: dict[str, Any] = {}
    p = _latest(list((r / "e1").glob("*.json")))
    if p:
        d = _json(p)
        out["e1"] = {
            "source": d["source"],
            "overall": d["overall"],
            "ci95_f1": d["ci95_f1"],
            "by_coverage_tag": d["by_coverage_tag"],
            "per_task": d["per_task"],
            "runs": len(list((r / "e1").glob("*.json"))),
            "receipt": receipt(d, p, src),
        }
    p = _latest(list((r / "e5").glob("*.json")))
    if p:
        d = _json(p)
        out["e5"] = {"arms": d["arms"], "fault": d["fault"], "part": d.get("part"), "receipt": receipt(d, p, src)}
    e3 = []
    for p in sorted((r / "e3").glob("*.json")):
        d = _json(p)
        task = "pii" if "pii" in d else "links"
        e3.append(
            {"agent": d["agent"], "provider": d["provider"], "model": d["model"], "task": task, **d[task]}
            | {"receipt": receipt(d, p, src)}
        )
    out["e3"] = e3
    audits = sorted(p for p in (r / "data-audit").glob("*.json") if "_partial" not in p.name)
    if audits:
        d = _json(audits[-1])
        gates = d.get("gates") or d.get("results") or {}
        if isinstance(gates, list):
            gates = {g.get("gate") or g.get("id"): g for g in gates}
        out["audit"] = {
            "gates": {
                k: {"status": (v.get("status") if isinstance(v, dict) else v), "name": (v or {}).get("name")}
                for k, v in gates.items()
            }
            if isinstance(gates, dict)
            else {},
            "receipt": receipt(d, audits[-1], src),
        }
    out["experiments"] = experiments_status(src)
    return out


def experiments_status(src: Path) -> list[dict[str, Any]]:
    """Preregistration status per experiment, plus answer counts of the latest bundle for E2/E7 while they run."""
    rows = []
    for p in sorted((src / "docs" / "experiments").glob("E*.md")):
        text = p.read_text(encoding="utf-8")
        title = text.splitlines()[0].lstrip("# ").strip()
        st = "registered" if re.search(r"^Status: registered", text, re.M) else "draft"
        exp = p.name.split("_", 1)[0]
        bundle = _latest(list((src / "results" / "bundles").glob(f"{exp}_*")))
        answered = sum(sum(1 for _ in f.open(encoding="utf-8")) for f in bundle.glob("answers_*.jsonl")) if bundle else None
        graded = bool(bundle and (bundle / "summary.json").exists())
        row: dict[str, Any] = {"id": exp, "title": title, "prereg": st, "answers": answered, "graded": graded}
        if bundle and not graded:
            row["arms"] = arm_progress(bundle, src / "truth" / "questions" / "bank.jsonl")
        rows.append(row)
    return rows


def arm_progress(bundle: Path, bank: Path) -> list[dict[str, Any]]:
    """Answers recorded per arm against the plan (questions x repeats). Counts only, never accuracy."""
    try:
        cfg = _json(bundle / "started.json")["config"]
    except (OSError, KeyError, ValueError):
        return []
    questions = sum(1 for line in bank.open(encoding="utf-8") if line.strip()) if bank.exists() else None
    repeats = int(cfg.get("repeats", 1))
    out = []
    for arm in cfg.get("arms", []):
        name = str(arm.get("name"))
        done = sum(sum(1 for _ in f.open(encoding="utf-8")) for f in bundle.glob(f"answers_{name}_r*.jsonl"))
        out.append({"name": name, "done": done, "planned": questions * repeats if questions else None})
    return out


# ------------------------------------------------------------------------------------------------- main


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--source", default=str(ROOT), help="checkout holding truth/, datasets/ and results/")
    ap.add_argument("--out", default=str(ROOT / "web" / "public" / "data"))
    a = ap.parse_args()
    src, out = Path(a.source), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    from lakehouse.store import Lakehouse

    manifest = _json(src / "truth" / "manifest.json")
    lh = Lakehouse.open(src / "datasets" / "lakehouse")
    f = facts(lh)
    refs = {x.get("source_ref") for v in f["by_entity"].values() for x in v}
    pii_spec = yaml.safe_load((src / "estate" / "spec" / "pii.yaml").read_text(encoding="utf-8"))
    # current projection, as E5 scores it: closed and superseded rows stay in the fact stack, not here
    lin = lineage(manifest, lh.current_edges(), pii_spec["propagation_policy"]["carries"])
    refs |= {e.get("source_ref") for v in lin["captured"].values() for e in v}
    git = git_state()
    meta = {
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "site_commit": (git["commit"] or "")[:12],
        "site_dirty": git["dirty"],
        "tier": manifest.get("tier"),
        "manifest_sha256": (manifest.get("content_sha256") or "")[:12],
        "licence": "Olist data CC BY-NC-SA 4.0 (metadata only on this site; no rows)",
    }
    bundles = {
        "estate.json": estate(src, manifest) | {"run": run_replay(src)},
        "lineage.json": lin,
        "facts.json": f | {"snapshots": snapshots(lh)},
        "raw.json": raw_sources(src, {r for r in refs if r}),
        "results.json": results(src),
    }
    for name, body in bundles.items():
        (out / name).write_text(json.dumps(meta | body, default=str, separators=(",", ":")), encoding="utf-8")
        print(f"{name}: {(out / name).stat().st_size // 1024} KiB")
    sample = out / "ol_sample.jsonl"
    sample.write_text("".join(json.dumps(e, separators=(",", ":")) + "\n" for e in ol_sample(src)), encoding="utf-8")
    print(f"{sample.name}: {sample.stat().st_size // 1024} KiB")


if __name__ == "__main__":
    main()
