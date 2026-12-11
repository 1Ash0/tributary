"""E3 scorer: enrichment quality of the PII classifier and glossary linker against T2 truth.

    python -m estate.score.e3 --run results/enrichment/<run record>.json   # refuses unless E3 is registered (rule 8)

PII truth (positives): every column in truth `pii` plus every column it `propagates_to` (they hold the same
values). Universe: the columns the agent was asked about. Link truth: the glossary `links`. Metrics: precision,
recall, F1, with 95% bootstrap intervals over columns (PII) or terms (links); calibration as expected calibration
error (10 equal-width bins on stated confidence that the label is correct) plus the reliability table.
This module runs in the scoring process only; agents never import it (rule 6).
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from estate.score.e1 import preregistration_problem
from harness.stats import percentile_interval
from lakehouse.store import Lakehouse
from tools.config import ROOT, git_state

PREREG = ROOT / "docs" / "experiments" / "E3_enrichment_quality.md"
SEED, RESAMPLES, BINS = 20261211, 2000, 10


def prf(tp: int, fp: int, fn: int) -> dict[str, float | None]:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {"precision": p, "recall": r, "f1": f}


def pii_truth(manifest: dict[str, Any]) -> set[str]:
    out = set()
    for p in manifest["pii"]:
        out.add(p["column"])
        out.update(p.get("propagates_to", []))
    return out


def calibration(pairs: Sequence[tuple[float, bool]], bins: int = BINS) -> dict[str, Any]:
    """pairs = (stated confidence that the prediction is correct, whether it was correct)."""
    table = []
    ece = 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        inb = [(c, ok) for c, ok in pairs if lo <= c < hi or (b == bins - 1 and c == 1.0)]
        if not inb:
            continue
        conf = sum(c for c, _ in inb) / len(inb)
        acc = sum(ok for _, ok in inb) / len(inb)
        ece += len(inb) / len(pairs) * abs(conf - acc)
        table.append({"bin": [lo, hi], "n": len(inb), "mean_confidence": conf, "accuracy": acc})
    return {"ece": ece if pairs else None, "reliability": table}


def bootstrap(units: list[tuple[int, int, int]], n: int = RESAMPLES, seed: int = SEED) -> list[float | None]:
    """95% interval of F1 resampling units (each a (tp, fp, fn) triple)."""
    if not units:
        return [None, None]
    rng = random.Random(seed)
    vals = []
    for _ in range(n):
        s = [units[rng.randrange(len(units))] for _ in units]
        f = prf(sum(u[0] for u in s), sum(u[1] for u in s), sum(u[2] for u in s))["f1"]
        if f is not None:
            vals.append(f)
    vals.sort()
    return list(percentile_interval(vals)) if vals else [None, None]


def score_pii(obs: list[dict[str, Any]], truth: set[str]) -> dict[str, Any]:
    units, pairs = [], []
    for o in obs:
        v = json.loads(o["body_json"])["value"]
        pos = o["entity_id"] in truth
        units.append((int(v["is_pii"] and pos), int(v["is_pii"] and not pos), int(not v["is_pii"] and pos)))
        pairs.append((float(v["confidence"]), v["is_pii"] == pos))
    tot = [sum(u[i] for u in units) for i in range(3)]
    return {
        "n_columns": len(obs),
        "positives": sum(o["entity_id"] in truth for o in obs),
        **prf(*tot),
        "f1_ci95": bootstrap(units),
        **calibration(pairs),
    }


def score_links(obs: list[dict[str, Any]], manifest: dict[str, Any]) -> dict[str, Any]:
    truth = {g["term"]: set(g["links"]) for g in manifest["glossary"]}
    got: dict[str, dict[str, float]] = {t: {} for t in truth}
    for o in obs:
        v = json.loads(o["body_json"])["value"]
        got.setdefault(v["term"], {})[o["entity_id"]] = float(v["confidence"])
    units, pairs = [], []
    for term, links in truth.items():
        g = got.get(term, {})
        units.append((len(links & set(g)), len(set(g) - links), len(links - set(g))))
        pairs += [(c, col in links) for col, c in g.items()]
    tot = [sum(u[i] for u in units) for i in range(3)]
    return {"n_terms": len(truth), **prf(*tot), "f1_ci95": bootstrap(units), **calibration(pairs)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, type=Path, help="run record written by agents.enrichment.run")
    ap.add_argument("--manifest", default=str(ROOT / "truth" / "manifest.json"))
    args = ap.parse_args(argv)
    problem = preregistration_problem(PREREG)
    if problem:
        print(f"make score (E3): REFUSED, rule 8: {problem}", file=sys.stderr)
        return 2
    record = json.loads(args.run.read_text(encoding="utf-8"))
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    obs = [
        o
        for o in Lakehouse.open().arrow("observations").to_pylist()
        if o["provenance"] == "agent-suggested" and o["recorded_at"].isoformat() == record["recorded_at"]
    ]
    if not obs:  # a mismatch must not score as an empty run
        print(f"E3: no observations recorded at {record['recorded_at']}", file=sys.stderr)
        return 2
    kinds = {o["kind"] for o in obs}
    state = git_state(require=True)
    out: dict[str, Any] = {
        "experiment": "E3",
        **state,
        "run_record": str(args.run.resolve().relative_to(ROOT.resolve())),
        "agent": record["agent"],
        "provider": record["provider"],
        "model": record.get("model"),
        "tier": manifest["tier"],
        "data_version": manifest["content_sha256"],
        "seed": SEED,
    }
    if "pii_classification" in kinds:
        out["pii"] = score_pii([o for o in obs if o["kind"] == "pii_classification"], pii_truth(manifest))
    if "glossary_link" in kinds:
        out["links"] = score_links([o for o in obs if o["kind"] == "glossary_link"], manifest)
    dest = ROOT / "results" / "e3" / f"{args.run.stem}__{state['commit'][:7]}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=1, default=str) + "\n", encoding="utf-8")
    for k in ("pii", "links"):
        if k in out:
            print(k, {m: out[k][m] for m in ("precision", "recall", "f1", "f1_ci95", "ece")})
    print(f"wrote {dest.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
