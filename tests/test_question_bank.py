from __future__ import annotations

import json
from pathlib import Path

from estate.checks.harness_gates import dq10_problems, review_sample
from harness.questions import bank as qb

M = {
    "column_edges": [
        {"src": "raw.o.price", "dst": "stg.o.price", "type": "identity"},
        {"src": "stg.o.price", "dst": "mart.f.gmv", "type": "aggregation"},
        {"src": "pii.c.email", "dst": "stg.c.email", "type": "identity"},
        {"src": "stg.c.email", "dst": "mart.d.email", "type": "identity"},
    ],
    "datasets": [
        {"name": "stg.c", "columns": [{"name": "email"}]},
        {"name": "mart.f", "columns": [{"name": "gmv"}]},
        {"name": "mart.d", "columns": [{"name": "email"}]},
    ],
    "pii": [{"column": "pii.c.email", "kind": "email", "propagates_to": ["stg.c.email", "mart.d.email"]}],
    "glossary": [{"term": "GMV", "definition": "d", "links": ["mart.f.gmv"]}],
    "metrics": [{"id": "gmv", "name": "Gross", "columns": ["stg.o.price"]}],
}


def test_generation_is_deterministic_and_checkers_hold() -> None:
    a, b = qb.generate(M), qb.generate(M)
    assert a == b and qb.bank_sha256(a) == qb.bank_sha256(b)
    by = {(q.category, q.subject): q for q in a}
    assert qb.answer(by[("impact", "raw.o.price")], M) == ["mart.f.gmv"]
    assert by[("impact", "raw.o.price")].difficulty == {"hops": 2, "aggregation": True, "op_types": 2}
    assert qb.answer(by[("root_cause", "mart.d.email")], M) == ["pii.c.email"]
    assert all(qb.grade(q, {"answer": qb.answer(q, M)}, M)["correct"] for q in a)


def test_grading() -> None:
    q = next(q for q in qb.generate(M) if q.category == "root_cause" and q.subject == "mart.f.gmv")
    assert qb.grade(q, '{"answer": ["raw.o.price"]}', M)["correct"]
    partial = qb.grade(q, {"answer": ["raw.o.price", "raw.x.y"]}, M)
    assert not partial["correct"] and partial["precision"] == 0.5 and partial["recall"] == 1.0
    assert qb.grade(q, "not json", M) == {"correct": False, "f1": 0.0, "precision": None, "recall": 0.0, "parsed": False}


def test_dq10_requires_human_review(tmp_path: Path) -> None:
    mp, bp, rp = tmp_path / "m.json", tmp_path / "bank.jsonl", tmp_path / "review.jsonl"
    mp.write_text(json.dumps(M), encoding="utf-8")
    qb.build(mp, bp, tmp_path / "prompts.jsonl")
    probs, _ = dq10_problems(mp, bp, rp)
    assert probs and "pending human" in probs[0]
    ids = review_sample(qb.load(bp))
    rp.write_text(
        "".join(json.dumps({"id": i, "reviewed_by": "asmit", "verdict": "ok"}) + "\n" for i in ids), encoding="utf-8"
    )
    assert dq10_problems(mp, bp, rp)[0] == []
    prompts = (tmp_path / "prompts.jsonl").read_text(encoding="utf-8")
    assert 'mart.f.gmv"]' not in prompts and "subject" not in prompts
