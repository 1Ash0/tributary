"""DQ12 annotation quality (DATA.md §5): agreement between two labelling passes of T1 items.

Pass files: docs/annotation/labels/pass1.jsonl (all items) and pass2.jsonl (the double-annotated subset).
Only items present in pass2 are compared. Uncertain edges are excluded and counted.
  edge-set F1 between passes >= 0.90
  Cohen's kappa on transformation types of edges both passes found >= 0.80
  double-annotated items >= 20% of pass1 items
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from tools.config import ROOT

LABELS = ROOT / "docs" / "annotation" / "labels"
F1_MIN, KAPPA_MIN, SHARE_MIN = 0.90, 0.80, 0.20


def read_pass(path: Path) -> list[dict[str, Any]]:
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if line.strip():
            row = json.loads(line)
            missing = {"item", "src", "dst", "type", "origin"} - row.keys()
            if missing:
                raise ValueError(f"{path.name}:{n}: missing {sorted(missing)}")
            rows.append(row)
    return rows


def cohen_kappa(a: list[str], b: list[str]) -> float | None:
    if not a:
        return None
    n = len(a)
    po = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in ca.keys() | cb.keys()) / (n * n)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def agreement(pass1: list[dict[str, Any]], pass2: list[dict[str, Any]]) -> dict[str, Any]:
    items2 = {r["item"] for r in pass2}
    items1 = {r["item"] for r in pass1}

    def edges(rows: list[dict[str, Any]]) -> dict[tuple[str, str, str], str]:
        return {(r["item"], r["src"], r["dst"]): r["type"] for r in rows if r["item"] in items2 and not r.get("uncertain")}

    e1, e2 = edges(pass1), edges(pass2)
    both = sorted(e1.keys() & e2.keys())
    tp, fp, fn = len(both), len(e2.keys() - e1.keys()), len(e1.keys() - e2.keys())
    f1 = 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None
    return {
        "items_pass1": len(items1),
        "items_double": len(items2 & items1),
        "share_double": len(items2 & items1) / len(items1) if items1 else 0.0,
        "edge_f1": f1,
        "kappa_types": cohen_kappa([e1[k] for k in both], [e2[k] for k in both]),
        "uncertain": sum(1 for r in pass1 + pass2 if r.get("uncertain")),
        "model_prelabelled": sum(1 for r in pass1 if r["origin"] == "model-prelabelled"),
    }


def dq12_problems(labels: Path = LABELS) -> tuple[list[str], dict[str, Any]]:
    p1, p2 = labels / "pass1.jsonl", labels / "pass2.jsonl"
    if not p1.exists():
        return ["no T1 labels yet: needs human annotation under docs/annotation/GUIDELINES.md (pending human)"], {}
    first = read_pass(p1)
    metrics: dict[str, Any] = {
        "items_pass1": len({r["item"] for r in first}),
        "edges_pass1": len(first),
        "uncertain_pass1": sum(1 for r in first if r.get("uncertain")),
        "model_only": sum(1 for r in first if r["origin"] == "model-only"),
    }
    probs = []
    if metrics["model_only"]:
        probs.append(
            f"{metrics['model_only']} of {len(first)} labels are model-only (not human-verified); T1 needs every label "
            "verified by a human (DATA.md §5)"
        )
    if not p2.exists():
        probs.append("no second pass (labels/pass2.jsonl): agreement cannot be measured (pending human)")
        return probs, metrics
    m = agreement(first, read_pass(p2))
    metrics |= m
    if m["share_double"] < SHARE_MIN:
        probs.append(f"only {m['share_double']:.0%} of items double-annotated (need {SHARE_MIN:.0%})")
    if m["edge_f1"] is None or m["edge_f1"] < F1_MIN:
        probs.append(f"edge-set F1 {m['edge_f1']} < {F1_MIN}")
    if m["kappa_types"] is None or m["kappa_types"] < KAPPA_MIN:
        probs.append(f"Cohen's kappa {m['kappa_types']} < {KAPPA_MIN}")
    return probs, metrics
