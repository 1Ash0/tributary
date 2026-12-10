"""Load the Estate's C3 lineage (`parsed-sql`) and crawled schema (`crawled`) into the lakehouse.

    python -m lakehouse.load_estate [--root DIR]

Never reads truth/ (rule 6): inputs are the warehouse catalog and the Estate SQL only.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from lakehouse.store import Lakehouse, dumps
from lineage.crawl import crawl_schema
from lineage.estate import estate_lineage
from tools.config import load_config, warehouse_dsn


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    args = ap.parse_args(argv)
    cfg = load_config()
    lh = Lakehouse.open(Path(args.root) if args.root else None)
    schema = crawl_schema(warehouse_dsn(cfg))
    entities: list[dict[str, object]] = []
    edges: list[dict[str, object]] = []
    for table, cols in schema.items():
        ref = f"estate:information_schema.columns:{table}"
        entities.append({"kind": "dataset", "qualified_name": table, "provenance": "crawled", "source_ref": ref})
        for col, dtype in cols.items():
            entities.append(
                {
                    "kind": "column",
                    "qualified_name": f"{table}.{col}",
                    "attrs_json": dumps({"type": dtype}),
                    "provenance": "crawled",
                    "source_ref": ref,
                }
            )
            edges.append(
                {
                    "src_id": table,
                    "dst_id": f"{table}.{col}",
                    "kind": "has_column",
                    "provenance": "crawled",
                    "source_ref": ref,
                }
            )
    for job, lin in estate_lineage(cfg):
        for e in lin.edges:
            edges.append(
                {
                    "src_id": e.src,
                    "dst_id": e.dst,
                    "kind": "lineage_column",
                    "transform_type": e.type,
                    "confidence": e.confidence,
                    "provenance": e.provenance,
                    "source_ref": f"estate:sql:{job}",
                }
            )
        for i in lin.indirect:
            edges.append(
                {
                    "src_id": i.src,
                    "dst_id": i.dst_dataset,
                    "kind": "lineage_indirect",
                    "transform_type": i.type,
                    "confidence": i.confidence,
                    "provenance": i.provenance,
                    "source_ref": f"estate:sql:{job}",
                }
            )
    print(lh.sync("estate:", edges, entities), lh.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
