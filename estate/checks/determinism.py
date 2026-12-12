"""DQ11 determinism: the same seed and inputs give identical hashes (DATA.md §4).

`fingerprint()` hashes everything the Estate generates from the spec and the raw files without a database:
the truth manifest, each synthetic PII table and the question bank. DQ11 runs it in fresh processes with different
PYTHONHASHSEED values and requires identical output, then compares the PII hashes with the warehouse.
Staging and marts are checked by estate.checks.build_determinism, which builds them twice in a scratch database.

    python -m estate.checks.determinism    # prints the fingerprint as JSON
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from typing import Any

import yaml

from estate.generator.manifest import build_manifest
from estate.pii.generate import generate_table, rows_sha256
from harness.questions import bank as qb
from tools.config import ROOT, Config, load_config, path_of

COVERS = ["truth manifest", "synthetic PII tables", "question bank", "staging and mart tables"]
PENDING: list[str] = []


def ids_from_raw_file(sources: dict[str, Any], source_key: str) -> list[str]:
    table, _, column = source_key.rpartition(".")
    entry = next(f for f in sources["files"] if f["table"] == table)
    with (ROOT / sources["raw_dir"] / entry["name"]).open("r", encoding="utf-8-sig", newline="") as f:
        return [row[column] for row in csv.DictReader(f)]


def fingerprint(cfg: Config) -> dict[str, str]:
    spec_dir = path_of(cfg, "spec_dir")
    sources = yaml.safe_load((spec_dir / "sources.yaml").read_text(encoding="utf-8"))
    pii = yaml.safe_load((spec_dir / "pii.yaml").read_text(encoding="utf-8"))
    manifest = build_manifest(spec_dir)
    out = {"manifest": str(manifest["content_sha256"]), "question_bank": qb.bank_sha256(qb.generate(manifest))}
    for t in pii["tables"]:
        rows = generate_table(t, ids_from_raw_file(sources, t["source_keys"]), pii["generator"])
        out[t["name"]] = rows_sha256(rows, [t["key"]] + [c["name"] for c in t["columns"]])
    return out


def fingerprint_in_subprocess(hash_seed: str) -> dict[str, str]:
    env = {**os.environ, "PYTHONHASHSEED": hash_seed}
    r = subprocess.run(
        [sys.executable, "-m", "estate.checks.determinism"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env=env,
        check=False,
    )
    if r.returncode:
        raise RuntimeError(f"fingerprint subprocess failed: {r.stderr[-1500:]}")
    result: dict[str, str] = json.loads(r.stdout)
    return result


def main() -> int:
    print(json.dumps(fingerprint(load_config()), sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
