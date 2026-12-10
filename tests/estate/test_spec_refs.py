"""The spec reference check passes on the real spec and fails on deliberately broken copies."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from estate.checks.spec_refs import check_spec

SPEC = Path(__file__).resolve().parents[2] / "estate" / "spec"


def broken_copy(tmp_path: Path, file: str, old: str, new: str) -> Path:
    dst = tmp_path / "spec"
    shutil.copytree(SPEC, dst)
    target = dst / file
    text = target.read_text(encoding="utf-8")
    assert text.count(old) == 1, f"mutation anchor not unique in {file}: {old!r}"
    target.write_text(text.replace(old, new), encoding="utf-8")
    return dst


def test_real_spec_passes() -> None:
    result = check_spec(SPEC)
    assert result.problems == []
    assert result.summary == {"models": 18, "columns": 117, "dags": 7, "tasks": 16, "assets": 4}


@pytest.mark.parametrize(
    ("file", "old", "new", "expected"),
    [
        pytest.param(
            "models.yaml",
            "inputs: [stg.reviews.review_score],                      type: aggregation",
            "inputs: [stg.reviews.review_scor],                      type: aggregation",
            "input stg.reviews.review_scor does not exist",
            id="misspelled-input",
        ),
        pytest.param(
            "pipelines.yaml",
            "  - {name: pii_sellers_ready,   produced_by",
            "  - {name: pii_vendors_ready,   produced_by",
            "schedule asset pii_sellers_ready is not defined",
            id="missing-asset",
        ),
        pytest.param(
            "pipelines.yaml",
            "outputs: [ops.row_count_log]",
            "outputs: [mart.kpi_snapshot]",
            "mart.kpi_snapshot: written by several tasks",
            id="two-writers",
        ),
        pytest.param(
            "models.yaml",
            "    grain: [product_category_name]",
            "    grain: [category_name]",
            "grain column category_name is not a column",
            id="bad-grain",
        ),
        pytest.param(
            "metrics.yaml",
            "links: [mart.monthly_kpis.aov]",
            "links: [mart.monthly_kpis.average_order_value]",
            "glossary AOV: mart.monthly_kpis.average_order_value does not exist",
            id="dangling-glossary-link",
        ),
        pytest.param(
            "models.yaml",
            "inputs: [stg.customers.email],",
            "inputs: [stg.customers.city],",
            "mart.dim_customers.email: pii column with no pii input",
            id="pii-without-pii-input",
        ),
    ],
)
def test_broken_spec_fails(tmp_path: Path, file: str, old: str, new: str, expected: str) -> None:
    result = check_spec(broken_copy(tmp_path, file, old, new))
    assert any(expected in p for p in result.problems), result.problems
