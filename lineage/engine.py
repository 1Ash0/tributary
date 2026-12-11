"""C3 SQL column-lineage engine (ARCHITECTURE.md C3). Provenance label of every edge: `parsed-sql`.

    analyze(sql, target, schema, dialect) -> Lineage

Pipeline: sqlglot parse -> qualify against a crawled schema (expands SELECT *, resolves names and CTE
shadowing) -> scope traversal from each output column down to base-table columns -> edges with a type.

Type of a direct edge = the strongest construct on the path from the base column to the output column, by rank
aggregation > window > conditional > transformation > identity, where
  window:       inside a window function (OVER), whatever the function;
  aggregation:  inside an aggregate function not under OVER;
  conditional:  inside CASE / COALESCE / IF / NULLIF;
  transformation: inside any other expression;  identity: a bare column reference (renames allowed).
Indirect edges (target = the whole output table): WHERE / HAVING / QUALIFY columns -> filter; JOIN ON / USING
columns -> join; GROUP BY and PARTITION BY columns -> group_by. Indirect edges of every scope the output reads
from (CTEs, subqueries, union branches) count, because they decide which rows reach the output.
Confidence 1.0 when every column resolved to a known base table; 0.5 when the schema lacked the table and the
engine had to trust the written qualifier.
Statements handled: SELECT, CREATE TABLE AS, INSERT ... SELECT (target column list or position), MERGE
(UPDATE SET / INSERT VALUES from the USING source; ON columns are join edges). Others raise Unsupported.
"""

from __future__ import annotations

from collections.abc import Iterable
from contextvars import ContextVar
from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import Scope, build_scope

PROVENANCE = "parsed-sql"
RANK = {"identity": 0, "transformation": 1, "conditional": 2, "window": 3, "aggregation": 4}
CONDITIONAL = (exp.Case, exp.Coalesce, exp.If, exp.Nullif)
Schema = dict[str, dict[str, str]]


class Unsupported(ValueError):
    pass


@dataclass(frozen=True)
class Edge:
    src: str
    dst: str
    type: str
    confidence: float = 1.0
    provenance: str = PROVENANCE


@dataclass(frozen=True)
class IndirectEdge:
    src: str
    dst_dataset: str
    type: str
    confidence: float = 1.0
    provenance: str = PROVENANCE


@dataclass
class Lineage:
    target: str
    edges: set[Edge] = field(default_factory=set)
    indirect: set[IndirectEdge] = field(default_factory=set)
    warnings: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- helpers


def selects(node: exp.Expr) -> list[exp.Expr]:
    """Projections of a query node (empty for anything that is not a query)."""
    return list(node.selects) if isinstance(node, exp.Query) else []


def stronger(a: str, b: str) -> str:
    return a if RANK[a] >= RANK[b] else b


def construct_type(node: exp.Expr, stop: exp.Expr) -> str:
    """Strongest construct between a column reference `node` and the projection root `stop`."""
    kind = "identity"
    cur: exp.Expr | None = node.parent
    while cur is not None and cur is not stop.parent:
        if isinstance(cur, exp.Window):
            kind = stronger(kind, "window")
        elif isinstance(cur, exp.AggFunc) and not isinstance(cur.parent, exp.Window):
            kind = stronger(kind, "aggregation")
        elif isinstance(cur, CONDITIONAL):
            kind = stronger(kind, "conditional")
        elif not isinstance(cur, (exp.Alias, exp.Paren, exp.Column)):
            kind = stronger(kind, "transformation")
        if cur is stop:
            break
        cur = cur.parent
    return kind


def iter_ancestors(node: exp.Expr, stop: exp.Expr) -> list[exp.Expr]:
    out: list[exp.Expr] = []
    cur: exp.Expr | None = node
    while cur is not None and cur is not stop:
        out.append(cur)
        cur = cur.parent
    return out


def in_partition(node: exp.Expr, stop: exp.Expr) -> bool:
    """True if `node` sits in a window's PARTITION BY (a group_by indirect edge, not a value input)."""
    cur: exp.Expr | None = node
    while cur is not None and cur is not stop:
        parent = cur.parent
        if isinstance(parent, exp.Window) and cur in (parent.args.get("partition_by") or []):
            return True
        cur = parent
    return False


CATALOG: ContextVar[str | None] = ContextVar("CATALOG", default=None)  # per call; stripped from names


def table_name(t: exp.Table) -> str:
    parts = [p for p in (t.catalog, t.db, t.name) if p]
    if CATALOG.get() and len(parts) == 3 and parts[0] == CATALOG.get():
        parts = parts[1:]
    return ".".join(parts)


def nested(schema: Schema, catalog: str | None) -> dict[str, object]:
    """'db.table' keys -> the nested mapping sqlglot expects ({catalog: {db: {table: cols}}} when a catalog is set)."""
    out: dict[str, dict[str, object]] = {}
    for key, cols in schema.items():
        db, _, table = key.rpartition(".")
        if not db:
            return dict(schema)  # flat table names: sqlglot reads them as is
        out.setdefault(db, {})[table] = cols
    return {catalog: out} if catalog else dict(out)


@dataclass
class Resolver:
    schema: Schema
    target: str
    warnings: list[str]
    memo: dict[tuple[int, str], set[tuple[str, str, float]]] = field(default_factory=dict)
    owner: dict[int, Scope] = field(default_factory=dict)  # id(Select node) -> its scope, subqueries included
    proj_filters: set[tuple[str, str, float]] = field(default_factory=set)  # filters inside scalar subqueries

    def index(self, root: Scope) -> None:
        for sc in root.traverse():
            self.owner[id(sc.expression)] = sc

    def column_sources(self, scope: Scope, col: exp.Column) -> set[tuple[str, str, float]]:
        """Base columns behind `col`, resolved in the scope of its own SELECT, then outward (correlated
        references), each with the strongest construct met on the way."""
        sc: Scope | None = self.owner.get(id(col.find_ancestor(exp.Select)), scope)
        while sc is not None:
            source = sc.sources.get(col.table)
            if isinstance(source, exp.Table):
                name = table_name(source)
                conf = 1.0 if name in self.schema else 0.5
                return {(f"{name}.{col.name}", "identity", conf)}
            if isinstance(source, Scope):
                return self.output_sources(source, col.name)
            sc = sc.parent
        self.warnings.append(f"unresolved column {col.sql()}")
        return set()

    def output_sources(self, scope: Scope, name: str) -> set[tuple[str, str, float]]:
        key = (id(scope), name)
        if key in self.memo:
            return self.memo[key]
        self.memo[key] = set()
        out: set[tuple[str, str, float]] = set()
        expr = scope.expression
        if isinstance(expr, exp.SetOperation):  # UNION etc.: every branch feeds the column at the same POSITION
            names = [p.alias_or_name for p in selects(expr)]
            if name in names:
                i = names.index(name)
                for branch in scope.set_operation_scopes:
                    bn = [p.alias_or_name for p in selects(branch.expression)]
                    if i < len(bn):
                        out |= self.output_sources(branch, bn[i])
        else:
            for proj in selects(expr):
                if proj.alias_or_name != name:
                    continue
                for c in proj.find_all(exp.Column):
                    if in_partition(c, proj):
                        continue
                    inner = c.find_ancestor(exp.Select)
                    if (
                        inner is not None
                        and inner is not expr
                        and not any(a in selects(inner) for a in iter_ancestors(c, inner))
                    ):  # WHERE/JOIN of a scalar subquery: shapes rows, carries no value
                        self.proj_filters |= {(s, "filter", cf) for s, _, cf in self.column_sources(scope, c)}
                        continue
                    here = construct_type(c, proj)
                    for src, kind, conf in self.column_sources(scope, c):
                        out.add((src, stronger(kind, here), conf))
        self.memo[key] = out
        return out

    def indirect(self, scope: Scope) -> set[tuple[str, str, float]]:
        """(base column, indirect type, confidence) for every row-shaping column in `scope` and below."""
        out: set[tuple[str, str, float]] = set()
        expr = scope.expression

        def add(nodes: Iterable[exp.Expr], kind: str) -> None:
            for n in nodes:
                for c in n.find_all(exp.Column):
                    out.update((s, kind, conf) for s, _, conf in self.column_sources(scope, c))

        if isinstance(expr, exp.Select):
            add([x for x in (expr.args.get("where"), expr.args.get("having"), expr.args.get("qualify")) if x], "filter")
            for j in expr.args.get("joins") or []:
                add([x for x in (j.args.get("on"),) if x], "join")
                for ident in j.args.get("using") or []:
                    for side in scope.sources:
                        src = scope.sources[side]
                        if isinstance(src, exp.Table):
                            out.add((f"{table_name(src)}.{ident.name}", "join", 1.0))
            group = expr.args.get("group")
            if group:
                add(group.expressions, "group_by")
            for w in expr.find_all(exp.Window):
                if w.find_ancestor(exp.Select) is expr:  # not windows inside CTEs or subqueries of this scope
                    add(w.args.get("partition_by") or [], "group_by")
        for child in scope.set_operation_scopes + list(s for s in scope.sources.values() if isinstance(s, Scope)):
            out |= self.indirect(child)
        return out


# --------------------------------------------------------------------------- entry points


def qualified(sql: str, schema: Schema, dialect: str, catalog: str | None = None) -> exp.Expr:
    tree = sqlglot.parse_one(sql, read=dialect)
    try:
        return qualify(
            tree,
            schema=nested(schema, catalog) if schema else None,
            catalog=catalog,
            dialect=dialect,
            validate_qualify_columns=False,
            identify=False,
        )
    except sqlglot.errors.OptimizeError:  # qualify mutates in place: start again from a fresh parse
        return qualify(
            sqlglot.parse_one(sql, read=dialect),
            schema=None,
            dialect=dialect,
            validate_qualify_columns=False,
            expand_stars=False,
            identify=False,
        )


def from_select(select: exp.Expr, target: str, schema: Schema, out_names: list[str] | None = None) -> Lineage:
    lin = Lineage(target)
    scope = build_scope(select)
    if scope is None:
        raise Unsupported("no query scope")
    r = Resolver(schema, target, lin.warnings)
    r.index(scope)
    first = (
        select
        if isinstance(select, exp.Select)
        else scope.set_operation_scopes[0].expression
        if scope.set_operation_scopes
        else select
    )
    names = [p.alias_or_name for p in selects(first)]
    for i, name in enumerate(names):
        dst = out_names[i] if out_names and i < len(out_names) else name
        if name == "*":
            lin.warnings.append("unexpanded SELECT * (schema missing a source table)")
        for src, kind, conf in r.output_sources(scope, name):
            lin.edges.add(Edge(src, f"{target}.{dst}", kind, conf))
    for src, kind, conf in r.indirect(scope) | r.proj_filters:
        lin.indirect.add(IndirectEdge(src, target, kind, conf))
    return collapse(lin)


def collapse(lin: Lineage) -> Lineage:
    """One edge per (src, dst): the strongest type and the lowest confidence over every path."""
    best: dict[tuple[str, str], Edge] = {}
    for e in lin.edges:
        b = best.get((e.src, e.dst))
        best[(e.src, e.dst)] = (
            e if b is None else Edge(e.src, e.dst, stronger(b.type, e.type), min(b.confidence, e.confidence))
        )
    ind: dict[tuple[str, str, str], IndirectEdge] = {}
    for i in lin.indirect:
        j = ind.get((i.src, i.dst_dataset, i.type))
        ind[(i.src, i.dst_dataset, i.type)] = i if j is None or i.confidence < j.confidence else j
    lin.edges, lin.indirect = set(best.values()), set(ind.values())
    return lin


def analyze(
    sql: str, target: str | None = None, schema: Schema | None = None, dialect: str = "postgres", catalog: str | None = None
) -> Lineage:
    """Column lineage of one statement. `target` names the output for a bare SELECT (e.g. a dbt model). `catalog`
    is the database name to strip from three-part names (e.g. "estate"), so outputs read schema.table."""
    schema = schema or {}
    CATALOG.set(catalog)
    tree = qualified(sql, schema, dialect, catalog)
    if isinstance(tree, (exp.Select, exp.SetOperation)):
        if not target:
            raise Unsupported("a bare SELECT needs a target name")
        return from_select(tree, target, schema)
    if isinstance(tree, exp.Create) and isinstance(tree.expression, (exp.Select, exp.SetOperation)):
        made = tree.this.this if isinstance(tree.this, exp.Schema) else tree.this
        return from_select(tree.expression, table_name(made), schema)
    if isinstance(tree, exp.Insert) and isinstance(tree.expression, (exp.Select, exp.SetOperation)):
        tgt = tree.this
        tbl = tgt.this if isinstance(tgt, exp.Schema) else tgt
        cols = [c.name for c in tgt.expressions] if isinstance(tgt, exp.Schema) else None
        if cols is None and table_name(tbl) in schema:  # no column list: positions of the target's columns
            cols = list(schema[table_name(tbl)])
        return from_select(tree.expression, table_name(tbl), schema, cols)
    if isinstance(tree, exp.Merge):
        return from_merge(tree, schema)
    raise Unsupported(f"statement type {type(tree).__name__}")


def from_merge(tree: exp.Merge, schema: Schema) -> Lineage:
    target = table_name(tree.this)
    using = tree.args["using"]
    src_query = using.this if isinstance(using, exp.Subquery) else None
    alias = using.alias_or_name
    lin = Lineage(target)
    inner = from_select(src_query, "__src__", schema) if src_query is not None else None
    feeds: dict[str, set[Edge]] = {}
    if inner:
        for e in inner.edges:
            feeds.setdefault(e.dst.removeprefix("__src__."), set()).add(e)
        lin.indirect |= {IndirectEdge(i.src, target, i.type, i.confidence) for i in inner.indirect}

    def map_value(dst_col: str, value: exp.Expr) -> None:
        for c in value.find_all(exp.Column):
            if c.table in (alias, "") and inner:
                for e in feeds.get(c.name, set()):
                    lin.edges.add(
                        Edge(e.src, f"{target}.{dst_col}", stronger(e.type, construct_type(c, value)), e.confidence)
                    )
            elif isinstance(using, exp.Table) and c.table == alias:
                lin.edges.add(Edge(f"{table_name(using)}.{c.name}", f"{target}.{dst_col}", construct_type(c, value)))

    def source_cols(c: exp.Column) -> list[tuple[str, float]]:
        if c.table != alias:
            return []
        if inner:
            return [(e.src, e.confidence) for e in feeds.get(c.name, set())]
        if isinstance(using, exp.Table):
            return [(f"{table_name(using)}.{c.name}", 1.0)]
        return []

    for when in tree.find_all(exp.When):
        cond = when.args.get("condition")
        if cond is not None:  # WHEN MATCHED AND <cond>: decides which rows are written
            for c in cond.find_all(exp.Column):
                lin.indirect |= {IndirectEdge(src, target, "filter", cf) for src, cf in source_cols(c)}
        then = when.args.get("then")
        if isinstance(then, exp.Update):
            for eq in then.expressions:
                map_value(eq.this.name, eq.expression)
        elif isinstance(then, exp.Insert):
            cols = [c.name for c in then.this.expressions] if isinstance(then.this, exp.Tuple) else []
            vals = then.expression.expressions if isinstance(then.expression, exp.Tuple) else []
            for col_name, val in zip(cols, vals, strict=False):
                map_value(col_name, val)
    on = tree.args.get("on")
    if on is not None:
        for c in on.find_all(exp.Column):
            if c.table == alias:
                lin.indirect |= {IndirectEdge(src, target, "join", cf) for src, cf in source_cols(c)}
            else:
                lin.indirect.add(IndirectEdge(f"{target}.{c.name}", target, "join"))
    return collapse(lin)
