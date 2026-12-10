"""Write classification facts into the lakehouse: declared seeds plus tags propagated along current lineage.

    python -m governance.load

Each tag is a `tagged_as` edge column -> `classification:<tag>`; source_ref names the propagation path.
"""

from __future__ import annotations

import sys

from governance.propagation import declared_policy, declared_seeds, propagate
from lakehouse.store import Lakehouse

SOURCE = "gov:"


def tag_facts(lh: Lakehouse) -> list[dict[str, object]]:
    lineage = [
        (e["src_id"], e["dst_id"], e["transform_type"], e["provenance"])
        for e in lh.current_edges()
        if e["kind"] == "lineage_column"
    ]
    tags = propagate(declared_seeds(), lineage, declared_policy())
    return [
        {
            "src_id": t.column,
            "dst_id": f"classification:{t.tag}",
            "kind": "tagged_as",
            "provenance": t.provenance,
            "source_ref": f"{SOURCE}{'>'.join(t.path)}",
        }
        for t in tags
    ]


def main() -> int:
    lh = Lakehouse.open()
    print(lh.sync(SOURCE, tag_facts(lh)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
