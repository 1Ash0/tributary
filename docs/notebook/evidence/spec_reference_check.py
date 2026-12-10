"""M0 reference check for estate/spec/ (a scripted subset of DQ7).

Usage: python -I spec_reference_check.py <path to estate/spec>
Exit code 0 when every check passes, 1 otherwise. Prints one line per problem.
This is M0 evidence, not the M1 generator or the real DQ7 gate.
"""
import sys
from pathlib import Path

import yaml

spec_dir = Path(sys.argv[1])
load = lambda name: yaml.safe_load((spec_dir / name).read_text(encoding="utf-8"))
sources, pii, models, metrics, pipelines = (
    load(n) for n in ("sources.yaml", "pii.yaml", "models.yaml", "metrics.yaml", "pipelines.yaml")
)
problems: list[str] = []

# Known tables and their columns, in definition order.
tables: dict[str, list[str]] = {}
for f in sources["files"]:
    tables[f["table"]] = list(f["columns"])
for t in pii["tables"]:
    tables[t["name"]] = [t["key"]] + [c["name"] for c in t["columns"]]
pii_cols = {f'{t["name"]}.{c["name"]}' for t in pii["tables"] for c in t["columns"] if c.get("pii")}
pii_cols |= {e["column"] for e in pii["real_columns_treated_as_sensitive"] if e.get("pii")}


def col_exists(ref: str) -> bool:
    table, _, col = ref.rpartition(".")
    return col in tables.get(table, [])


VALID_TYPES = {"identity", "transformation", "aggregation", "filter", "join", "window", "conditional"}
for m in models["models"]:
    name, cols = m["name"], [c["name"] for c in m["columns"]]
    if name in tables:
        problems.append(f"{name}: defined twice")
    for g in m["grain"]:
        if g not in cols:
            problems.append(f"{name}: grain column {g} is not a column")
    froms = set(m["from"])
    for f in froms:
        if f not in tables:
            problems.append(f"{name}: from {f} is not defined earlier (order or typo)")
    refs = [(c["name"], i, c["type"]) for c in m["columns"] for i in c["inputs"]]
    refs += [("indirect", i, d["type"]) for d in m.get("indirect", []) for i in d["inputs"]]
    for c in m["columns"]:
        if c["type"] not in VALID_TYPES:
            problems.append(f"{name}.{c['name']}: unknown type {c['type']}")
        if not c["inputs"] and c["type"] != "transformation":
            problems.append(f"{name}.{c['name']}: no inputs but type {c['type']}")
        if c.get("pii") and not any(i in pii_cols for i in c["inputs"]):
            problems.append(f"{name}.{c['name']}: pii column with no pii input")
    for col, ref, _ in refs:
        if not col_exists(ref):
            problems.append(f"{name}.{col}: input {ref} does not exist")
        elif ref.rpartition(".")[0] not in froms:
            problems.append(f"{name}.{col}: input {ref} comes from a table missing in `from`")
    tables[name] = cols
    pii_cols |= {f"{name}.{c['name']}" for c in m["columns"] if c.get("pii")}

for met in metrics["metrics"]:
    for ref in met["columns"] + [met["owner_model"]]:
        if not col_exists(ref):
            problems.append(f"metric {met['id']}: {ref} does not exist")
for term in metrics["glossary"]:
    for ref in term["links"]:
        if not col_exists(ref):
            problems.append(f"glossary {term['term']}: {ref} does not exist")
for s in pii["perturbation_sample"]:
    for ref in [s["source"]] + s["expected_downstream"]:
        if not col_exists(ref):
            problems.append(f"perturbation sample: {ref} does not exist")

# Pipelines: table references, writers, assets.
writers: dict[str, list[str]] = {}
task_ids: set[str] = set()
for dag in pipelines["dags"]:
    edges = {tuple(e.split(">>")) for e in dag.get("edges", [])}
    for t in dag["tasks"]:
        tid = f'{dag["id"]}.{t["id"]}'
        task_ids.add(tid)
        if t["ol_coverage"] not in pipelines["ol_coverage_tags"]:
            problems.append(f"{tid}: unknown ol_coverage {t['ol_coverage']}")
        for ref in t["inputs"] + t["outputs"]:
            if not ref.startswith("file:") and ref not in tables:
                problems.append(f"{tid}: table {ref} is not defined")
        for ref in t["outputs"]:
            if not ref.startswith("file:"):
                writers.setdefault(ref, []).append(tid)
    for a, b in edges:
        if a not in {t["id"] for t in dag["tasks"]} or b not in {t["id"] for t in dag["tasks"]}:
            problems.append(f"{dag['id']}: edge {a}>>{b} names a missing task")

# A table may have two writers only when one is pure DDL and an edge orders them (estate_ingest).
ORDERED_PAIRS = {("estate_ingest.create_raw_tables", "estate_ingest.copy_raw")}
for table, ws in writers.items():
    if len(ws) > 1 and tuple(ws) not in ORDERED_PAIRS:
        problems.append(f"{table}: written by several tasks without an approved ordering: {ws}")

for m in models["models"]:
    if "built_by" in m and m["name"] not in writers:
        problems.append(f"{m['name']}: built_by {m['built_by']} but no task outputs it")
    if m["name"] not in writers:
        problems.append(f"{m['name']}: no task outputs it")

asset_names = {a["name"] for a in pipelines["assets"]}
for a in pipelines["assets"]:
    if a["produced_by"] not in task_ids:
        problems.append(f"asset {a['name']}: producer {a['produced_by']} does not exist")
for dag in pipelines["dags"]:
    sched = dag["schedule"] if isinstance(dag["schedule"], list) else [dag["schedule"]]
    for s in sched:
        if s.startswith("asset:") and s[6:] not in asset_names:
            problems.append(f"{dag['id']}: schedule asset {s[6:]} is not defined")

n_cols = sum(len(m["columns"]) for m in models["models"])
n_tasks = sum(len(d["tasks"]) for d in pipelines["dags"])
print(f"models={len(models['models'])} columns={n_cols} dags={len(pipelines['dags'])} tasks={n_tasks} assets={len(asset_names)}")
for p in problems:
    print("PROBLEM", p)
print("PASS" if not problems else f"FAIL ({len(problems)} problems)")
sys.exit(1 if problems else 0)
