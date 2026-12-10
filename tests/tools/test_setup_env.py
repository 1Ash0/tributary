"""Pin parsing and drift detection used by `make setup` and `make check`."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools.setup_env import compare, format_digests, merge_pins, normalize, parse_digests, parse_pins

PINS = Path(__file__).resolve().parents[2] / "docs" / "pins"


def test_normalize_follows_pep503() -> None:
    assert normalize("PyYAML") == normalize("pyyaml") == "pyyaml"
    assert normalize("Foo_Bar") == normalize("foo-bar") == normalize("FOO..bar") == "foo-bar"


def test_parse_pins_ignores_comments_and_blanks() -> None:
    assert parse_pins("# header\n\nFoo_Bar==1.0  # why\nbaz==2.0\n") == {"foo-bar": "1.0", "baz": "2.0"}


@pytest.mark.parametrize(
    "line", ["foo>=1.0", "foo", "foo==1.0; python_version<'3.12'", "foo @ https://x/y.whl"]
)
def test_parse_pins_rejects_anything_but_exact_pins(line: str) -> None:
    with pytest.raises(ValueError, match="not an exact pin"):
        parse_pins(line)


def test_merge_pins_rejects_conflicts() -> None:
    assert merge_pins(["a==1\n", "b==2\n", "A==1\n"]) == {"a": "1", "b": "2"}
    with pytest.raises(ValueError, match="conflicting"):
        merge_pins(["a==1\n", "a==2\n"])


def test_compare_reports_missing_wrong_and_extra() -> None:
    drift = compare({"a": "1", "b": "2", "c": "3"}, {"a": "1", "b": "9", "d": "4"})
    assert drift.missing == {"c": "3"}
    assert drift.wrong == {"b": ("2", "9")}
    assert drift.extra == {"d": "4"}
    assert not drift.clean
    assert compare({"a": "1"}, {"a": "1", "z": "0"}, allow_extra=True).clean


def test_digest_file_round_trip() -> None:
    digests = {"postgres:16.16": "sha256:abc", "apache/airflow:3.4.0-python3.13": "sha256:def"}
    assert parse_digests(format_digests(digests)) == digests


@pytest.mark.parametrize("name", ["core-env.txt", "dev-env.txt", "dbt-env.txt", "airflow-env.txt"])
def test_committed_pin_files_are_exact(name: str) -> None:
    assert parse_pins((PINS / name).read_text(encoding="utf-8"))


def test_core_and_dev_pins_merge_without_conflict() -> None:
    texts = [(PINS / n).read_text(encoding="utf-8") for n in ("core-env.txt", "dev-env.txt")]
    merged = merge_pins(texts)
    assert {"pytest", "ruff", "mypy", "sqlglot", "pyiceberg"} <= merged.keys()
