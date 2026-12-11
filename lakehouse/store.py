"""C4 metadata lakehouse (ARCHITECTURE.md §3, C4): append-only Apache Iceberg tables, SQLite catalog, local
warehouse directory, queried with DuckDB.

Bitemporal: `recorded_at` is when the lakehouse learned a fact (transaction time; Iceberg snapshots also give
it), `valid_from`/`valid_to` is when the fact was true in the Estate. Nothing is updated or deleted: a fact
that stops being true is closed by appending the same key with `valid_to` set. Current state is a projection:
per key, the most recently recorded row, kept if it is still valid.

Every row has exactly one provenance label from CLAUDE.md rule 5 and a `source_ref` back to the raw record.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
from pyiceberg.catalog.sql import SqlCatalog
from pyiceberg.exceptions import NoSuchTableError
from pyiceberg.table import Table

from tools.config import ROOT

PROVENANCE = frozenset(
    {"declared", "extracted-ol", "parsed-sql", "query-log", "runtime", "crawled", "agent-suggested", "human-approved"}
)
NAMESPACE = "tributary"
TS = pa.timestamp("us", tz="UTC")

SCHEMAS: dict[str, pa.Schema] = {
    "raw_events": pa.schema(
        [
            ("ingest_id", pa.string()),
            ("received_at", TS),
            ("producer", pa.string()),
            ("event_type", pa.string()),
            ("run_id", pa.string()),
            ("payload_json", pa.string()),
            ("sha256", pa.string()),
            ("source_ref", pa.string()),
        ]
    ),
    "entities": pa.schema(
        [
            ("entity_id", pa.string()),
            ("kind", pa.string()),
            ("qualified_name", pa.string()),
            ("attrs_json", pa.string()),
            ("valid_from", TS),
            ("valid_to", TS),
            ("recorded_at", TS),
            ("provenance", pa.string()),
            ("source_ref", pa.string()),
        ]
    ),
    "edges": pa.schema(
        [
            ("edge_id", pa.string()),
            ("src_id", pa.string()),
            ("dst_id", pa.string()),
            ("kind", pa.string()),
            ("transform_type", pa.string()),
            ("confidence", pa.float64()),
            ("valid_from", TS),
            ("valid_to", TS),
            ("recorded_at", TS),
            ("provenance", pa.string()),
            ("source_ref", pa.string()),
        ]
    ),
    "observations": pa.schema(
        [
            ("obs_id", pa.string()),
            ("agent_id", pa.string()),
            ("entity_id", pa.string()),
            ("kind", pa.string()),
            ("body_json", pa.string()),
            ("confidence", pa.float64()),
            ("recorded_at", TS),
            ("provenance", pa.string()),
        ]
    ),
    "access_log": pa.schema(
        [
            ("access_id", pa.string()),
            ("agent_id", pa.string()),
            ("tool", pa.string()),
            ("resource_id", pa.string()),
            ("decision", pa.string()),
            ("policy_ids", pa.string()),
            ("otel_trace_id", pa.string()),
            ("otel_span_id", pa.string()),
            ("lineage_run_id", pa.string()),
            ("ts", TS),
        ]
    ),
}
EDGE_KINDS = frozenset(
    {
        "lineage_table",
        "lineage_column",
        "lineage_indirect",
        "has_column",
        "tagged_as",
        "linked_term",
        "accessed_by",
        "produced_by",
    }
)
ENTITY_KINDS = frozenset(
    {"dataset", "column", "job", "run", "dashboard", "term", "metric", "classification", "agent", "policy"}
)


def key(e: dict[str, Any]) -> tuple[Any, ...]:
    """Identity of an edge fact across versions."""
    return (e["src_id"], e["dst_id"], e["kind"], e.get("transform_type"), e["provenance"])


REQUIRED = {
    "raw_events": ("ingest_id", "received_at", "payload_json", "sha256", "source_ref"),
    "entities": ("entity_id", "kind", "qualified_name", "valid_from", "recorded_at", "provenance", "source_ref"),
    "edges": ("edge_id", "src_id", "dst_id", "kind", "valid_from", "recorded_at", "provenance", "source_ref"),
    "observations": ("obs_id", "agent_id", "entity_id", "kind", "body_json", "recorded_at", "provenance"),
    "access_log": ("access_id", "agent_id", "tool", "resource_id", "decision", "lineage_run_id", "ts"),
}


def stable_id(*parts: object) -> str:
    return hashlib.sha256("\x1f".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:24]


def now() -> datetime:
    return datetime.now(UTC)


@dataclass
class Lakehouse:
    root: Path

    @classmethod
    def open(cls, root: Path | None = None) -> Lakehouse:
        lh = cls(root or ROOT / "datasets" / "lakehouse")
        lh.root.mkdir(parents=True, exist_ok=True)
        return lh

    # ----------------------------------------------------------------- catalog

    def catalog(self) -> SqlCatalog:
        return SqlCatalog(
            "tributary",
            uri=f"sqlite:///{(self.root / 'catalog.db').as_posix()}",
            warehouse=(self.root / "warehouse").resolve().as_uri(),
            **{"py-io-impl": "pyiceberg.io.fsspec.FsspecFileIO"},  # PyArrow IO mangles Windows file URIs
        )

    def table(self, name: str) -> Table:
        cat = self.catalog()
        try:
            return cat.load_table((NAMESPACE, name))
        except NoSuchTableError:
            cat.create_namespace_if_not_exists(NAMESPACE)
            return cat.create_table((NAMESPACE, name), schema=SCHEMAS[name])

    # ----------------------------------------------------------------- writes (append only)

    def append(self, name: str, rows: Sequence[dict[str, Any]]) -> int:
        if not rows:
            return 0
        schema = SCHEMAS[name]
        for r in rows:
            extra = set(r) - set(schema.names)
            if extra:
                raise ValueError(f"{name}: unknown fields {sorted(extra)}")
            missing = [f for f in REQUIRED[name] if r.get(f) in (None, "")]
            if missing:  # rule 4: no fact without ids, a provenance and a link to its source
                raise ValueError(f"{name}: missing {missing}")
            if "provenance" in schema.names and r.get("provenance") not in PROVENANCE:
                raise ValueError(f"{name}: provenance {r.get('provenance')!r} is not one of rule 5's labels")
            if name == "edges" and r.get("kind") not in EDGE_KINDS:
                raise ValueError(f"edges: unknown kind {r.get('kind')!r}")
            if name == "entities" and r.get("kind") not in ENTITY_KINDS:
                raise ValueError(f"entities: unknown kind {r.get('kind')!r}")
        table = pa.Table.from_pylist([{f: r.get(f) for f in schema.names} for r in rows], schema=schema)
        self.table(name).append(table)
        return len(rows)

    def append_facts(
        self,
        edges: Iterable[dict[str, Any]] = (),
        entities: Iterable[dict[str, Any]] = (),
        recorded_at: datetime | None = None,
    ) -> tuple[int, int]:
        """Append edges and entities, filling ids, recorded_at and an open validity interval where missing."""
        ts = recorded_at or now()
        e_rows = []
        for e in edges:
            row = {"valid_from": ts, "valid_to": None, "confidence": 1.0, "transform_type": None} | e | {"recorded_at": ts}
            row["edge_id"] = row.get("edge_id") or stable_id(*key(row))
            e_rows.append(row)
        n_rows = []
        for n in entities:
            row = {"valid_from": ts, "valid_to": None, "attrs_json": "{}"} | n | {"recorded_at": ts}
            row["entity_id"] = row.get("entity_id") or stable_id(row["kind"], row["qualified_name"])
            n_rows.append(row)
        return self.append("edges", e_rows), self.append("entities", n_rows)

    def close_edges(self, keys: Iterable[tuple[Any, ...]], valid_to: datetime, recorded_at: datetime | None = None) -> int:
        """Record that edges keyed by `key()` stopped being true at `valid_to` (appends, never edits)."""
        ts = recorded_at or now()
        current = {key(r): r for r in self.current_edges(as_of=ts)}
        rows = [current[k] | {"valid_to": valid_to, "recorded_at": ts} for k in keys if k in current]
        return self.append("edges", rows)

    def sync(
        self,
        source: str,
        edges: Iterable[dict[str, Any]] = (),
        entities: Iterable[dict[str, Any]] = (),
        recorded_at: datetime | None = None,
    ) -> dict[str, int]:
        """Make the current facts whose source_ref starts with `source` equal to the given set: append new or
        changed facts, close (append valid_to) facts no longer present, leave unchanged facts alone. Idempotent:
        a second identical sync appends nothing."""
        ts = recorded_at or now()
        edges, entities = list(edges), list(entities)
        new_e = {key(e): e for e in edges}
        if len(new_e) != len(edges):
            raise ValueError(f"sync {source}: duplicate edge keys in input")
        cur_e = {key(r): r for r in self.current_edges(as_of=ts) if str(r["source_ref"]).startswith(source)}

        def changed(old: dict[str, Any], new: dict[str, Any]) -> bool:
            return any(old.get(k) != v for k, v in new.items() if k not in ("valid_from", "recorded_at", "edge_id"))

        add_e = [e for k, e in new_e.items() if k not in cur_e or changed(cur_e[k], e)]
        gone_e = [k for k in cur_e if k not in new_e]
        new_n = {(n["kind"], n["qualified_name"], n["provenance"]): n for n in entities}
        if len(new_n) != len(entities):
            raise ValueError(f"sync {source}: duplicate entity keys in input")
        cur_n = {
            (r["kind"], r["qualified_name"], r["provenance"]): r
            for r in self.current_entities(as_of=ts)
            if str(r["source_ref"]).startswith(source)
        }
        add_n = [n for k, n in new_n.items() if k not in cur_n or changed(cur_n[k], n)]
        gone_n = [cur_n[k] | {"valid_to": ts, "recorded_at": ts} for k in cur_n if k not in new_n]
        n_e, n_n = self.append_facts(add_e, add_n, recorded_at=ts)
        closed = self.close_edges(gone_e, valid_to=ts, recorded_at=ts) + self.append("entities", gone_n)
        return {"edges_added": n_e, "entities_added": n_n, "closed": closed}

    # ----------------------------------------------------------------- reads (DuckDB over Iceberg scans)

    def arrow(self, name: str) -> pa.Table:
        return self.table(name).scan().to_arrow()

    def query(self, sql: str, params: Sequence[Any] = (), **tables: pa.Table) -> list[dict[str, Any]]:
        con = duckdb.connect()
        try:
            for alias, t in tables.items():
                con.register(alias, t)
            rel = con.execute(sql, list(params))
            cols = [d[0] for d in rel.description]
            return [dict(zip(cols, row, strict=True)) for row in rel.fetchall()]
        finally:
            con.close()

    def current_edges(self, as_of: datetime | None = None, valid_at: datetime | None = None) -> list[dict[str, Any]]:
        """Projection: per key() (src, dst, kind, transform_type, provenance), the latest row recorded by `as_of`
        (a closing row wins a tie), kept if valid at `valid_at` (default: the same instant)."""
        as_of = as_of or now()
        valid_at = valid_at or as_of
        return self.query(
            """
            select * exclude (rn) from (
                select *, row_number() over (partition by src_id, dst_id, kind, transform_type, provenance
                                             order by recorded_at desc, valid_to is null, edge_id) as rn
                from edges where recorded_at <= ?
            ) where rn = 1 and valid_from <= ? and (valid_to is null or valid_to > ?)
            """,
            (as_of, valid_at, valid_at),
            edges=self.arrow("edges"),
        )

    def lineage(
        self,
        node: str,
        direction: str = "downstream",
        depth: int = 10,
        as_of: datetime | None = None,
        kinds: Sequence[str] = ("lineage_column", "lineage_table"),
        provenance: Sequence[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Nodes reachable from `node` over current edges as of `as_of`, with the provenance of the edge that
        reached them and the hop count. Recursive SQL over the projection (gate G17)."""
        if direction not in ("downstream", "upstream"):
            raise ValueError("direction must be downstream or upstream")
        edges = [
            e
            for e in self.current_edges(as_of)
            if e["kind"] in kinds and (provenance is None or e["provenance"] in provenance)
        ]
        a, b = ("src_id", "dst_id") if direction == "downstream" else ("dst_id", "src_id")
        tbl = pa.Table.from_pylist(
            [{"a": e[a], "b": e[b], "provenance": e["provenance"], "kind": e["kind"]} for e in edges],
            schema=pa.schema([("a", pa.string()), ("b", pa.string()), ("provenance", pa.string()), ("kind", pa.string())]),
        )
        return self.query(
            """
            with recursive walk(node, provenance, kind, hops, path) as (
                select b, provenance, kind, 1, [a, b] from g where a = ?
                union all
                select g.b, g.provenance, g.kind, walk.hops + 1, list_append(walk.path, g.b)
                from walk join g on g.a = walk.node
                where walk.hops < ? and not list_contains(walk.path, g.b)
            )
            select node, min(hops) as hops, list(distinct provenance order by provenance) as provenance
            from walk group by node order by hops, node
            """,
            (node, depth),
            g=tbl,
        )

    def current_entities(self, as_of: datetime | None = None) -> list[dict[str, Any]]:
        as_of = as_of or now()
        return self.query(
            """
            select * exclude (rn) from (
                select *, row_number() over (partition by kind, qualified_name, provenance
                                             order by recorded_at desc, valid_to is null) as rn
                from entities where recorded_at <= ?
            ) where rn = 1 and valid_from <= ? and (valid_to is null or valid_to > ?)
            """,
            (as_of, as_of, as_of),
            entities=self.arrow("entities"),
        )

    def search(self, text: str, as_of: datetime | None = None, limit: int = 20) -> list[dict[str, Any]]:
        """Entities whose name or attributes contain `text` (case-insensitive), current as of `as_of` (G18)."""
        as_of = as_of or now()
        return self.query(
            """
            select entity_id, kind, qualified_name, attrs_json, provenance from (
                select *, row_number() over (partition by entity_id, provenance
                                             order by recorded_at desc, valid_to is null) as rn
                from entities where recorded_at <= ?
            ) where rn = 1 and valid_from <= ? and (valid_to is null or valid_to > ?)
              and (contains(lower(qualified_name), lower(?)) or contains(lower(attrs_json), lower(?)))
            order by length(qualified_name), qualified_name limit ?
            """,
            (as_of, as_of, as_of, text, text, limit),
            entities=self.arrow("entities"),
        )

    def facts_for(self, entity: str, as_of: datetime | None = None) -> dict[str, list[dict[str, Any]]]:
        """Every current fact that mentions `entity` (by qualified name): entity rows and edges in or out."""
        as_of = as_of or now()
        ents = [r for r in self.current_entities(as_of) if r["qualified_name"] == entity]
        edges = [e for e in self.current_edges(as_of) if entity in (e["src_id"], e["dst_id"])]
        return {"entities": ents, "edges": edges}


def dumps(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
