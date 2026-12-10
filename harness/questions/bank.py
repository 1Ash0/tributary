"""C9 question bank (DATA.md §3.5): questions generated from the truth manifest by templates; every answer is
computed by a checker from truth at grading time, never stored or hand-typed.

    python -m harness.questions.bank build        # writes truth/questions/bank.jsonl and the agent prompt file
    python -m harness.questions.bank show QID     # prints one question and its computed answer (for reviewers)

Categories: impact, root_cause, compliance, discovery, definition. Difficulty tags: hops (longest shortest path
from the question's subject to an answer), aggregation (an aggregation edge on some path), op_types (distinct
transformation types on those paths).

Isolation (rule 6): this module reads truth/ and runs only in the harness process. Agents receive the prompt
file (id + prompt, no params, no answers) under datasets/harness/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections import deque
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from tools.config import ROOT

BANK = ROOT / "truth" / "questions" / "bank.jsonl"
PROMPTS = ROOT / "datasets" / "harness" / "prompts.jsonl"
MANIFEST = ROOT / "truth" / "manifest.json"
SEED = 20261211
BASE = ("raw.", "pii.")
PER_CATEGORY = {"impact": 30, "root_cause": 30, "compliance": 30, "discovery": 8, "definition": 5}
FORMAT_SET = 'Answer with a JSON object {"answer": [ ... ]} listing fully qualified column names (schema.table.column).'
FORMAT_BOOL = 'Answer with a JSON object {"answer": true} or {"answer": false}.'


@dataclass(frozen=True)
class Question:
    id: str
    category: str
    subject: str
    prompt: str
    difficulty: dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------- truth graph


@dataclass
class Graph:
    down: dict[str, list[tuple[str, str]]]
    up: dict[str, list[tuple[str, str]]]

    @classmethod
    def of(cls, manifest: dict[str, Any]) -> Graph:
        down: dict[str, list[tuple[str, str]]] = {}
        up: dict[str, list[tuple[str, str]]] = {}
        for e in manifest["column_edges"]:
            down.setdefault(e["src"], []).append((e["dst"], e["type"]))
            up.setdefault(e["dst"], []).append((e["src"], e["type"]))
        return cls(down, up)

    def reach(self, start: str, direction: str) -> dict[str, tuple[int, frozenset[str]]]:
        """node -> (shortest hop count, edge types seen on any path to it)."""
        adj = self.down if direction == "down" else self.up
        hops: dict[str, int] = {}
        types: dict[str, set[str]] = {}
        q = deque([(start, 0, frozenset[str]())])
        while q:
            node, h, ts = q.popleft()
            for nxt, t in adj.get(node, []):
                nts = ts | {t}
                first = nxt not in hops
                if first:
                    hops[nxt] = h + 1
                grew = not nts <= types.get(nxt, set())
                types.setdefault(nxt, set()).update(nts)
                if first or grew:
                    q.append((nxt, h + 1, nts))
        return {n: (hops[n], frozenset(types[n])) for n in hops}


def difficulty(reached: dict[str, tuple[int, frozenset[str]]], answers: Iterable[str]) -> dict[str, Any]:
    ans = [a for a in answers if a in reached]
    if not ans:
        return {"hops": 0, "aggregation": False, "op_types": 0}
    types = frozenset().union(*(reached[a][1] for a in ans))
    return {"hops": max(reached[a][0] for a in ans), "aggregation": "aggregation" in types, "op_types": len(types)}


def pii_columns(manifest: dict[str, Any]) -> set[str]:
    out = set()
    for p in manifest["pii"]:
        out.add(p["column"])
        out.update(p.get("propagates_to", []))
    return out


def all_columns(manifest: dict[str, Any]) -> list[str]:
    return sorted(f"{d['name']}.{c['name']}" for d in manifest["datasets"] for c in d.get("columns", []))


# --------------------------------------------------------------------------- checkers (answers from truth)


def answer(q: Question, manifest: dict[str, Any]) -> list[str] | bool:
    g = Graph.of(manifest)
    if q.category == "impact":
        return sorted(n for n in g.reach(q.subject, "down") if n.startswith("mart."))
    if q.category == "root_cause":
        return sorted(n for n in g.reach(q.subject, "up") if n.startswith(BASE))
    if q.category == "compliance":
        return q.subject in pii_columns(manifest)
    if q.category == "discovery":
        return sorted(next(t["links"] for t in manifest["glossary"] if t["term"] == q.subject))
    if q.category == "definition":
        return sorted(next(m["columns"] for m in manifest["metrics"] if m["id"] == q.subject))
    raise KeyError(f"no checker for category {q.category}")


CHECKERS = frozenset({"impact", "root_cause", "compliance", "discovery", "definition"})


def parse(reply: str | dict[str, Any] | None) -> Any:
    if reply is None:
        return None
    if isinstance(reply, str):
        try:
            reply = json.loads(reply)
        except ValueError:
            return None
    return reply.get("answer") if isinstance(reply, dict) else None


def grade(q: Question, reply: str | dict[str, Any] | None, manifest: dict[str, Any]) -> dict[str, Any]:
    """correct = exact match. For set answers also precision/recall/F1 (partial credit, secondary metric)."""
    want = answer(q, manifest)
    got = parse(reply)
    if isinstance(want, bool):
        ok = isinstance(got, bool) and got == want
        return {"correct": ok, "f1": 1.0 if ok else 0.0, "parsed": got is not None}
    if not isinstance(got, list) or not all(isinstance(x, str) for x in got):
        return {"correct": False, "f1": 0.0, "precision": None, "recall": 0.0, "parsed": False}
    gs, ws = set(got), set(want)
    tp = len(gs & ws)
    p = tp / len(gs) if gs else None
    r = tp / len(ws) if ws else 1.0
    f1 = 2 * p * r / (p + r) if p and r else (1.0 if not gs and not ws else 0.0)
    return {"correct": gs == ws, "f1": f1, "precision": p, "recall": r, "parsed": True}


# --------------------------------------------------------------------------- generation


def qid(category: str, subject: str) -> str:
    return hashlib.sha256(f"{category}|{subject}".encode()).hexdigest()[:12]


def make(category: str, subject: str, prompt: str, diff: dict[str, Any]) -> Question:
    return Question(qid(category, subject), category, subject, prompt, diff)


def generate(manifest: dict[str, Any], seed: int = SEED) -> list[Question]:
    rng = random.Random(seed)
    g = Graph.of(manifest)
    out: list[Question] = []

    def take(cands: list[Question], n: int) -> list[Question]:
        return sorted(rng.sample(cands, min(n, len(cands))), key=lambda q: q.id)

    impact = []
    for s in sorted({e["src"] for e in manifest["column_edges"] if e["src"].startswith(BASE)}):
        r = g.reach(s, "down")
        ans = [n for n in r if n.startswith("mart.")]
        if ans:
            impact.append(
                make(
                    "impact",
                    s,
                    f"If the values in column {s} change, which columns in the mart schema "
                    f"can change as a result? {FORMAT_SET}",
                    difficulty(r, ans),
                )
            )
    root = []
    for m in sorted({e["dst"] for e in manifest["column_edges"] if e["dst"].startswith("mart.")}):
        r = g.reach(m, "up")
        ans = [n for n in r if n.startswith(BASE)]
        if ans:
            root.append(
                make(
                    "root_cause",
                    m,
                    f"Column {m} shows a wrong value. Which source columns (schemas raw and "
                    f"pii) is it computed from, directly or indirectly? {FORMAT_SET}",
                    difficulty(r, ans),
                )
            )
    pii = pii_columns(manifest)
    cols = [c for c in all_columns(manifest) if c.startswith(("stg.", "mart."))]
    pos = [c for c in cols if c in pii]
    neg = [c for c in cols if c not in pii]
    n_pos = min(len(pos), PER_CATEGORY["compliance"] // 2)
    comp_subjects = rng.sample(pos, n_pos) + rng.sample(neg, min(len(neg), PER_CATEGORY["compliance"] - n_pos))
    comp = [make("compliance", c, f"Does column {c} contain personal data (PII)? {FORMAT_BOOL}", {}) for c in comp_subjects]
    disc = [
        make("discovery", t["term"], f'Which columns carry the business concept "{t["term"]}"? {FORMAT_SET}', {})
        for t in manifest["glossary"]
    ]
    defs = [
        make("definition", m["id"], f'Which columns is the metric "{m["name"]}" computed from? {FORMAT_SET}', {})
        for m in manifest["metrics"]
    ]
    for cat, cands in (
        ("impact", impact),
        ("root_cause", root),
        ("compliance", comp),
        ("discovery", disc),
        ("definition", defs),
    ):
        out += take(cands, PER_CATEGORY[cat])
    return out


def bank_sha256(qs: list[Question]) -> str:
    return hashlib.sha256("\n".join(json.dumps(asdict(q), sort_keys=True) for q in qs).encode()).hexdigest()


def load(path: Path = BANK) -> list[Question]:
    return [Question(**json.loads(line)) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def build(manifest_path: Path = MANIFEST, bank: Path = BANK, prompts: Path = PROMPTS) -> list[Question]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    qs = generate(manifest)
    bank.parent.mkdir(parents=True, exist_ok=True)
    bank.write_text("".join(json.dumps(asdict(q), sort_keys=True) + "\n" for q in qs), encoding="utf-8")
    prompts.parent.mkdir(parents=True, exist_ok=True)
    prompts.write_text("".join(json.dumps({"id": q.id, "prompt": q.prompt}) + "\n" for q in qs), encoding="utf-8")
    return qs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    show = sub.add_parser("show")
    show.add_argument("qid")
    args = ap.parse_args(argv)
    if args.cmd == "build":
        qs = build()
        cats: dict[str, int] = {}
        for q in qs:
            cats[q.category] = cats.get(q.category, 0) + 1
        print(f"{len(qs)} questions {cats}; bank sha256 {bank_sha256(qs)[:12]}")
    else:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        q = next(q for q in load() if q.id == args.qid)
        print(json.dumps(asdict(q) | {"answer": answer(q, manifest)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
