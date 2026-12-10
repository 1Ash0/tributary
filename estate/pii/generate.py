"""Deterministic synthetic PII (DATA.md §3.1, `estate/spec/pii.yaml`). Pure: no database, no clock, no globals.

Every value is a function of (seed, table, id, column position) only:
- each row gets its own Faker instance seed, sha256(f"{seed}|{table}|{id}"), so row order and process
  (PYTHONHASHSEED) do not matter, and adding an id never changes another id's values;
- columns are drawn in spec order from that seeded instance;
- for `unique: true` columns, ids are visited in sorted order; a value already taken is re-drawn from
  sha256(f"{seed}|{table}|{id}|{column}|{attempt}") until it is free. The result depends on the id set,
  which is fixed by the raw data.
The Faker version is part of the output contract (DQ11): `check_faker_version` refuses any other version.

This module is imported both by `make estate` and by the Airflow PII tasks, so both write identical values.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import Any

import faker as faker_pkg
from faker import Faker

MAX_ATTEMPTS = 1000


class FakerVersionError(RuntimeError):
    pass


def check_faker_version(required: str) -> None:
    installed = faker_pkg.VERSION
    if installed != required:
        raise FakerVersionError(f"Faker {installed} installed, spec requires {required} (seeded output differs)")


def seed_for(*parts: object) -> int:
    digest = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def draw(fake: Faker, provider: str) -> str:
    value = getattr(fake, provider)()
    if not isinstance(value, str):
        raise TypeError(f"Faker provider {provider} returned {type(value).__name__}, expected str")
    return value


def generate_table(table: dict[str, Any], ids: Sequence[str], generator: dict[str, Any]) -> list[dict[str, str]]:
    """Rows for one `pii.yaml` table, one per id, in sorted id order. Raises on duplicate or empty ids."""
    check_faker_version(str(generator["version"]))
    if len(set(ids)) != len(ids):
        raise ValueError(f"{table['name']}: ids are not unique")
    if any(not i for i in ids):
        raise ValueError(f"{table['name']}: empty id")
    fake = Faker(generator["locale"])
    seed, name, key = generator["seed"], table["name"], table["key"]
    columns = table["columns"]
    rows: list[dict[str, str]] = []
    for i in sorted(ids):
        fake.seed_instance(seed_for(seed, name, i))
        row = {key: i}
        for c in columns:
            row[c["name"]] = draw(fake, c["faker"])
        rows.append(row)
    for c in columns:
        if c.get("unique"):
            make_unique(rows, c, fake, seed, name, key)
    return rows


def make_unique(rows: list[dict[str, str]], column: dict[str, Any], fake: Faker, seed: int, table: str, key: str) -> None:
    taken: set[str] = set()
    col = column["name"]
    for row in rows:  # rows are in sorted id order
        attempt = 0
        while row[col] in taken:
            attempt += 1
            if attempt > MAX_ATTEMPTS:
                raise RuntimeError(f"{table}.{col}: no unique value for id {row[key]} after {MAX_ATTEMPTS} tries")
            fake.seed_instance(seed_for(seed, table, row[key], col, attempt))
            row[col] = draw(fake, column["faker"])
        taken.add(row[col])


def rows_sha256(rows: Sequence[dict[str, str]], columns: Sequence[str]) -> str:
    """Content hash of rows in the given column order: one tab-separated, newline-terminated line per row,
    rows sorted by the first column. Values must not contain tab or newline (checked)."""
    h = hashlib.sha256()
    for row in sorted(rows, key=lambda r: r[columns[0]]):
        values = [row[c] for c in columns]
        if any("\t" in v or "\n" in v or "\r" in v for v in values):
            raise ValueError(f"value with tab or newline in row {values[0]}")
        h.update(("\t".join(values) + "\n").encode("utf-8"))
    return h.hexdigest()
