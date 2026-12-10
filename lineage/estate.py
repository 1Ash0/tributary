"""Run C3 over the Estate's real SQL: dbt's compiled models and the task SQL, against the crawled schema.

python -m lineage.estate     # prints per-statement edge counts and warnings (no comparison with truth)
"""

from __future__ import annotations

import sys

from estate.checks.perturbation import compile_dbt
from estate.sql import statements
from lineage.crawl import crawl_schema
from lineage.engine import Lineage, Unsupported, analyze
from tools.config import Config, load_config, warehouse_dsn

CATALOG = "estate"
TASK_SQL = {
    "merge_category_daily": "estate_category_merge.merge_category_daily",
    "snapshot_kpis": "estate_category_merge.snapshot_kpis",
}


def estate_lineage(cfg: Config) -> list[tuple[str, Lineage]]:
    """(job id, lineage) per statement that produces column lineage. dbt models are keyed `dbt:<model>`."""
    schema = crawl_schema(warehouse_dsn(cfg))
    out: list[tuple[str, Lineage]] = []
    for node in sorted(compile_dbt()["nodes"].values(), key=lambda n: str(n["unique_id"])):
        if node["resource_type"] == "model":
            target = f"{node['schema']}.{node['alias']}"
            out.append((f"dbt:{target}", analyze(node["compiled_code"], target, schema, catalog=CATALOG)))
    for name, job in TASK_SQL.items():
        for stmt in statements(name):
            try:
                out.append((job, analyze(stmt, schema=schema, catalog=CATALOG)))
            except Unsupported:
                continue  # DDL and DELETE carry no column lineage
    return out


def main() -> int:
    for job, lin in estate_lineage(load_config()):
        print(
            f"{job:52} {lin.target:28} edges={len(lin.edges):3} indirect={len(lin.indirect):3} warnings={len(lin.warnings)}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
