"""Raw loader file checks (offline) and the DQ1 card parser."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest

from estate.checks.data_audit import card_problems
from estate.load.raw import check_file, read_header, split_table

CSV = b'\xef\xbb\xbfa,b\r\n1,"x\r\ny"\r\n2,\r\n'


def entry_for(path: Path, **over: Any) -> dict[str, Any]:
    return {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "columns": ["a", "b"]} | over


def test_header_strips_bom_only(tmp_path: Path) -> None:
    p = tmp_path / "f.csv"
    p.write_bytes(CSV)
    assert read_header(p) == ["a", "b"]


def test_check_file_accepts_matching_file(tmp_path: Path) -> None:
    p = tmp_path / "f.csv"
    p.write_bytes(CSV)
    assert check_file(entry_for(p), p) == hashlib.sha256(CSV).hexdigest()


def test_check_file_rejects_changed_bytes(tmp_path: Path) -> None:
    p = tmp_path / "f.csv"
    p.write_bytes(CSV)
    entry = entry_for(p)
    p.write_bytes(CSV.replace(b"2,", b"3,"))
    with pytest.raises(ValueError, match="sha256"):
        check_file(entry, p)


def test_check_file_rejects_wrong_header(tmp_path: Path) -> None:
    p = tmp_path / "f.csv"
    p.write_bytes(CSV)
    with pytest.raises(ValueError, match="header"):
        check_file(entry_for(p, columns=["a", "c"]), p)


def test_split_table() -> None:
    assert split_table("raw.orders") == ("raw", "orders")
    with pytest.raises(ValueError):
        split_table("orders")


def test_card_parser_flags_missing_and_pending() -> None:
    text = "- Source URL: x\n- License / terms (quote): PENDING\n"
    probs = card_problems(text, "c")
    assert "c: field 'License / terms' is PENDING" in probs
    assert "c: field 'Forbidden uses' missing" in probs
    assert not any("Source URL" in p for p in probs)


@pytest.mark.parametrize("card", ["docs/data_cards/olist.md", "docs/data_cards/faker.md"])
def test_estate_cards_are_complete(card: str) -> None:
    root = Path(__file__).resolve().parents[2]
    assert card_problems((root / card).read_text(encoding="utf-8"), card) == []


def test_drift_ignores_differently_shaped_metrics() -> None:
    from estate.checks.data_audit import drift

    def report(nulls: int) -> dict[str, Any]:
        return {
            "gates": [
                {"gate": "DQ3", "metrics": {"raw.t": {"c": {"nulls": nulls}}, "pii.p": {"null_or_empty": {"k": 0}}}},
                {"gate": "DQ6", "metrics": {"raw.t": {"rows": 5}}},
            ]
        }

    assert drift(report(1), report(1)) == ["no drift"]
    assert drift(report(1), report(2)) == ["raw.t.c: nulls 1 -> 2"]
