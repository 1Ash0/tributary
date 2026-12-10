"""Pure parts of estate.airflow_support (Airflow itself only runs in Docker)."""

from __future__ import annotations

import pytest

from estate.airflow_support import checksum_command, copy_raw_statements, create_raw_statements, qident, sources


def test_raw_statements_cover_every_source_file() -> None:
    files = sources()["files"]
    creates = create_raw_statements()
    copies = copy_raw_statements()
    assert sum(s.startswith('create table "raw"') for s in creates) == len(files)
    assert sum(s.startswith("copy ") for s in copies) == len(files)
    for f in files:
        assert any(f"/srv/raw/olist/{f['name']}" in s for s in copies)
        assert any(f"<> {f['rows']} then" in s for s in copies)


def test_checksum_command_lists_every_hash() -> None:
    cmd = checksum_command()
    assert cmd.endswith("sha256sum -c -")
    assert all(f["sha256"] in cmd for f in sources()["files"])


def test_qident_refuses_unexpected_names() -> None:
    assert qident("raw.orders") == '"raw"."orders"'
    with pytest.raises(ValueError):
        qident('raw."x"; drop table y')
