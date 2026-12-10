"""DQ12 agreement maths."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from estate.checks.annotation import agreement, cohen_kappa, dq12_problems


def row(item: str, src: str, dst: str, t: str, **kw: object) -> dict[str, object]:
    return {"item": item, "src": src, "dst": dst, "type": t, "origin": "human-only"} | kw


def test_kappa_known_values() -> None:
    assert cohen_kappa(["a", "b"], ["a", "b"]) == 1.0
    assert cohen_kappa(["a", "a", "b", "b"], ["a", "b", "a", "b"]) == pytest.approx(0.0)
    assert cohen_kappa([], []) is None


def test_agreement_compares_only_double_items_and_skips_uncertain() -> None:
    p1 = [
        row("i1", "s.a", "t.a", "identity"),
        row("i1", "s.b", "t.b", "aggregation"),
        row("i2", "s.c", "t.c", "identity"),
        row("i1", "s.z", "t.z", "identity", uncertain=True),
    ]
    p2 = [row("i1", "s.a", "t.a", "identity"), row("i1", "s.b", "t.b", "window"), row("i1", "s.x", "t.x", "identity")]
    m = agreement(p1, p2)
    assert m["items_double"] == 1 and m["share_double"] == 0.5
    assert m["edge_f1"] == pytest.approx(2 * 2 / (2 * 2 + 1 + 0))
    assert m["uncertain"] == 1


def test_dq12_pending_without_labels(tmp_path: Path) -> None:
    probs, _ = dq12_problems(tmp_path)
    assert probs and "pending human" in probs[0]


def test_dq12_passes_on_perfect_agreement(tmp_path: Path) -> None:
    rows = [row("i1", "s.a", "t.a", "identity"), row("i1", "s.b", "t.b", "aggregation")]
    for name in ("pass1", "pass2"):
        (tmp_path / f"{name}.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    assert dq12_problems(tmp_path)[0] == []


def test_dq12_rejects_model_only_labels(tmp_path: Path) -> None:
    rows = [row("i1", "s.a", "t.a", "identity", origin="model-only")]
    (tmp_path / "pass1.jsonl").write_text(json.dumps(rows[0]), encoding="utf-8")
    probs, m = dq12_problems(tmp_path)
    assert m["model_only"] == 1
    assert any("model-only" in p for p in probs) and any("no second pass" in p for p in probs)
