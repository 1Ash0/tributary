from __future__ import annotations

import json
from pathlib import Path

import pytest

from harness.questions import bank as qb
from harness.runner import experiment as ex
from harness.stats import ci, paired_difference
from tests.test_question_bank import M


def test_stats() -> None:
    mean, lo, hi = ci([1.0, 0.0, 1.0, 1.0])
    assert mean == 0.75 and lo is not None and hi is not None and lo <= 0.75 <= hi
    d = paired_difference({"a": 1.0, "b": 1.0, "c": 0.0}, {"a": 0.0, "b": 1.0})
    assert d["n"] == 2 and d["mean"] == 0.5
    assert ci([]) == (None, None, None)


def test_audit_problem_needs_every_gate(tmp_path: Path) -> None:
    assert "no full" in (ex.audit_problem(tmp_path) or "")
    (tmp_path / "20261211T100000+0000_abc1234.json").write_text(
        json.dumps({"gates": [{"gate": "DQ1", "status": "pass"}]}), encoding="utf-8"
    )
    assert "did not run every gate" in (ex.audit_problem(tmp_path) or "")


def test_grade_and_summarise(tmp_path: Path) -> None:
    qs = {q.id: q for q in qb.generate(M)}
    lines = [{"id": q.id, "reply": {"answer": qb.answer(q, M)}, "error": None} for q in qs.values()]
    lines[0]["reply"] = "garbage"
    f = tmp_path / "a.jsonl"
    f.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    g = ex.grade_file(f, qs, M)
    s = ex.summarise(g)
    assert s["n"] == len(qs) and s["accuracy"][0] == (len(qs) - 1) / len(qs)


def test_refuses_without_prereg(tmp_path: Path) -> None:
    cfg = tmp_path / "c.yaml"
    cfg.write_text("experiment: EX\nprereg: docs/experiments/does_not_exist.md\nseed: 1\narms: []\n", encoding="utf-8")
    assert ex.main([str(cfg)]) == 2


def test_no_context_needs_llm(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        ex.run_arm(
            {"name": "x", "agent": "baseline", "no_context": True, "lakehouse": "default"}, tmp_path / "p", tmp_path, 1, 0
        )


def test_unanswered_questions_are_graded_wrong(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from harness.questions import bank as qb
    from harness.runner.experiment import grade_file

    monkeypatch.setattr(qb, "answer", lambda q, m: ["stg.orders.order_id"])

    qs = {q.id: q for q in qb.load()[:3]}
    first = next(iter(qs))
    answers = tmp_path / "a.jsonl"
    answers.write_text(json.dumps({"id": first, "reply": ""}) + "\n", encoding="utf-8")
    grades = grade_file(answers, qs, {})
    assert [g["id"] for g in grades] == list(qs)
    assert all(not g["correct"] for g in grades)
    assert sum(g["error"] == "no answer recorded" for g in grades) == 2


def test_runner_quota_code_matches_agent() -> None:
    """Read the agent's constant from source: importing harness.runner.agent would install the truth guard here."""
    import re

    import harness.runner.experiment as ex
    from tools.config import ROOT

    src = (ROOT / "harness" / "runner" / "agent.py").read_text(encoding="utf-8")
    m = re.search(r"^QUOTA_EXIT = (\d+)", src, re.M)
    assert m and int(m.group(1)) == ex.QUOTA_EXIT


def test_audit_gate_reads_real_report_names(tmp_path: Path) -> None:
    from estate.checks.data_audit import ALL_GATES
    from harness.runner.experiment import audit_problem

    def report(name: str, failing: str | None = None) -> None:
        gates = [{"gate": g, "status": "fail" if g == failing else "pass"} for g in ALL_GATES]
        (tmp_path / name).write_text(json.dumps({"gates": gates}), encoding="utf-8")

    assert audit_problem(tmp_path) is not None
    report("20261211T100000+0000_abc1234.json")
    assert audit_problem(tmp_path) is None
    report("20261211T110000+0000_abc1234_partial.json", failing="DQ12")
    assert audit_problem(tmp_path) is None  # partial runs never count
    report("20261211T120000+0000_abc1234.json", failing="DQ12")
    assert "DQ12" in (audit_problem(tmp_path) or "")
