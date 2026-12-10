"""The one naming normaliser (ARCHITECTURE.md §3). Lakehouse ids are `schema.table` and `schema.table.column`
inside the Estate database; OpenLineage names (`estate.schema.table` in namespace `postgres://host:port`) and
three-part SQL names are reduced to that."""

from __future__ import annotations

ESTATE_DB = "estate"


def dataset_id(name: str, namespace: str = "") -> str:
    parts = name.split(".")
    if len(parts) == 3 and parts[0] == ESTATE_DB:
        parts = parts[1:]
    if namespace and not namespace.startswith("postgres://"):
        return f"{namespace}/{'.'.join(parts)}"  # non-warehouse datasets keep their namespace
    return ".".join(parts)


def column_id(dataset: str, column: str) -> str:
    return f"{dataset}.{column}"
