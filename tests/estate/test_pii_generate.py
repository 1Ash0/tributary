"""Synthetic PII generator: deterministic, order-independent, unique where required, safe email domains."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from estate.pii.generate import FakerVersionError, generate_table, rows_sha256

ROOT = Path(__file__).resolve().parents[2]
PII = yaml.safe_load((ROOT / "estate" / "spec" / "pii.yaml").read_text(encoding="utf-8"))
GEN = PII["generator"]
CUSTOMERS = PII["tables"][0]
IDS = [f"{i:032x}" for i in range(1, 401)]


def cols(table: dict[str, Any]) -> list[str]:
    return [table["key"]] + [c["name"] for c in table["columns"]]


def test_same_inputs_same_rows() -> None:
    assert generate_table(CUSTOMERS, IDS, GEN) == generate_table(CUSTOMERS, IDS, GEN)


def test_input_order_does_not_matter() -> None:
    assert generate_table(CUSTOMERS, IDS, GEN) == generate_table(CUSTOMERS, list(reversed(IDS)), GEN)


def test_adding_an_id_leaves_other_rows_alone() -> None:
    no_unique = CUSTOMERS | {"columns": [c | {"unique": False} for c in CUSTOMERS["columns"]]}
    before = {r["customer_id"]: r for r in generate_table(no_unique, IDS, GEN)}
    after = {r["customer_id"]: r for r in generate_table(no_unique, [*IDS, "f" * 32], GEN)}
    assert all(after[i] == before[i] for i in IDS)


def test_seed_changes_values() -> None:
    other = GEN | {"seed": GEN["seed"] + 1}
    assert generate_table(CUSTOMERS, IDS, GEN) != generate_table(CUSTOMERS, IDS, other)


def test_same_output_in_other_processes() -> None:
    code = (
        "import yaml; from pathlib import Path; from estate.pii.generate import generate_table, rows_sha256;"
        "p = yaml.safe_load(Path('estate/spec/pii.yaml').read_text(encoding='utf-8')); t = p['tables'][0];"
        "ids = [f'{i:032x}' for i in range(1, 401)];"
        "print(rows_sha256(generate_table(t, ids, p['generator']), [t['key']] + [c['name'] for c in t['columns']]))"
    )
    outs = {
        subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            cwd=ROOT,
            check=True,
            env={**os.environ, "PYTHONHASHSEED": seed},
        ).stdout.strip()
        for seed in ("1", "2")
    }
    assert outs == {rows_sha256(generate_table(CUSTOMERS, IDS, GEN), cols(CUSTOMERS))}


def test_unique_columns_are_unique_and_redraws_are_deterministic() -> None:
    # random_letter has 52 values, so 40 ids collide often and force the re-draw path.
    table = {
        "name": "pii.t",
        "key": "id",
        "columns": [{"name": "x", "faker": "random_letter", "unique": True}],
    }
    ids = [str(i) for i in range(40)]
    rows = generate_table(table, ids, GEN)
    values = [r["x"] for r in rows]
    assert len(set(values)) == 40
    assert rows == generate_table(table, list(reversed(ids)), GEN)


def test_emails_use_reserved_domains_only() -> None:
    for table in PII["tables"]:
        for row in generate_table(table, IDS, GEN):
            for c in table["columns"]:
                if c["kind"] == "email":
                    domain = row[c["name"]].rsplit("@", 1)[1]
                    assert domain in {"example.com", "example.net", "example.org"}, domain


def test_every_value_is_present() -> None:
    for row in generate_table(CUSTOMERS, IDS, GEN):
        assert all(row[c] for c in cols(CUSTOMERS))


def test_wrong_faker_version_is_refused() -> None:
    with pytest.raises(FakerVersionError):
        generate_table(CUSTOMERS, IDS, GEN | {"version": "1.0.0"})


def test_duplicate_or_empty_ids_are_refused() -> None:
    with pytest.raises(ValueError, match="not unique"):
        generate_table(CUSTOMERS, ["a", "a"], GEN)
    with pytest.raises(ValueError, match="empty"):
        generate_table(CUSTOMERS, ["a", ""], GEN)


def test_rows_hash_ignores_row_order_and_rejects_separators() -> None:
    rows = [{"k": "b", "v": "2"}, {"k": "a", "v": "1"}]
    assert rows_sha256(rows, ["k", "v"]) == rows_sha256(list(reversed(rows)), ["k", "v"])
    with pytest.raises(ValueError):
        rows_sha256([{"k": "a", "v": "x\ty"}], ["k", "v"])
