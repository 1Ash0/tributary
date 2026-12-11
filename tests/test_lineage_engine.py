"""C3 engine on small hand-written SQL (not Estate truth, to keep E1 uncontaminated)."""

from __future__ import annotations

import pytest

from lineage.engine import Edge, IndirectEdge, Unsupported, analyze

S = {
    "t": {"a": "int", "b": "int", "x": "int"},
    "u": {"k": "int", "v": "text"},
}


def edges(lin: object) -> set[tuple[str, str, str]]:
    return {(e.src, e.dst, e.type) for e in lin.edges}  # type: ignore[attr-defined]


def indirect(lin: object) -> set[tuple[str, str]]:
    return {(e.src, e.type) for e in lin.indirect}  # type: ignore[attr-defined]


def test_identity_transformation_conditional() -> None:
    lin = analyze("select a, b + 1 as b1, coalesce(x, a) as c from t", "out", S)
    assert edges(lin) == {
        ("t.a", "out.a", "identity"),
        ("t.b", "out.b1", "transformation"),
        ("t.x", "out.c", "conditional"),
        ("t.a", "out.c", "conditional"),
    }


def test_aggregation_through_cte_with_filter_and_group_by() -> None:
    sql = "with c as (select a, sum(b) as s from t where x > 1 group by a) select c.a, c.s from c"
    lin = analyze(sql, "out", S)
    assert ("t.b", "out.s", "aggregation") in edges(lin)
    assert ("t.a", "out.a", "identity") in edges(lin)
    assert indirect(lin) == {("t.x", "filter"), ("t.a", "group_by")}


def test_window_and_partition() -> None:
    lin = analyze("select first_value(b) over (partition by a order by x) as f from t", "out", S)
    assert edges(lin) == {("t.b", "out.f", "window"), ("t.x", "out.f", "window")}
    assert ("t.a", "group_by") in indirect(lin)


def test_join_keys_and_star_expansion() -> None:
    lin = analyze("select * from t join u on u.k = t.a", "out", S)
    assert ("u.v", "out.v", "identity") in edges(lin)
    assert {("u.k", "join"), ("t.a", "join")} <= indirect(lin)


def test_cte_shadowing_resolves_to_cte() -> None:
    sql = "with t as (select a * 2 as a from t) select a from t"
    assert edges(analyze(sql, "out", S)) == {("t.a", "out.a", "transformation")}


def test_count_star_reads_no_column() -> None:
    assert edges(analyze("select a, count(*) as n from t group by a", "out", S)) == {("t.a", "out.a", "identity")}


def test_union_branches() -> None:
    lin = analyze("select a from t union all select k from u", "out", S)
    assert edges(lin) == {("t.a", "out.a", "identity"), ("u.k", "out.a", "identity")}


def test_insert_select_maps_target_columns() -> None:
    lin = analyze("insert into tgt (p, q) select a, sum(b) from t group by a", schema=S)
    assert edges(lin) == {("t.a", "tgt.p", "identity"), ("t.b", "tgt.q", "aggregation")}


def test_merge_using_subquery() -> None:
    sql = (
        "merge into tgt d using (select a, sum(b) as s from t group by a) src on d.a = src.a "
        "when matched then update set s = src.s when not matched then insert (a, s) values (src.a, src.s)"
    )
    lin = analyze(sql, schema=S)
    assert {("t.b", "tgt.s", "aggregation"), ("t.a", "tgt.a", "identity")} <= edges(lin)
    assert ("t.a", "join") in indirect(lin)


def test_unknown_table_lowers_confidence() -> None:
    lin = analyze("select z.c from z", "out", S)
    assert {e.confidence for e in lin.edges} == {0.5}
    assert all(isinstance(e, Edge) and e.provenance == "parsed-sql" for e in lin.edges)
    assert all(isinstance(e, IndirectEdge) for e in lin.indirect)


def test_bare_select_needs_target_and_ddl_is_unsupported() -> None:
    with pytest.raises(Unsupported):
        analyze("select a from t", schema=S)
    with pytest.raises(Unsupported):
        analyze("drop table t")


def test_partition_inside_cte_resolves_in_its_own_scope() -> None:
    sql = "with r as (select first_value(b) over (partition by a order by x) as f from t) select distinct f from r"
    lin = analyze(sql, "out", S)
    assert not lin.warnings
    assert ("t.a", "group_by") in indirect(lin)


def test_subqueries_resolve_in_their_own_scope() -> None:
    lin = analyze("select a from t where exists (select 1 from u where u.k = t.a and u.v = 'y')", "out", S)
    assert not lin.warnings and {("u.k", "filter"), ("u.v", "filter"), ("t.a", "filter")} <= indirect(lin)
    lin = analyze("select a from t where a in (select k from u)", "out", S)
    assert not lin.warnings and ("u.k", "filter") in indirect(lin)


def test_scalar_subquery_value_and_correlation() -> None:
    lin = analyze("select a, (select max(v) from u where u.k = t.a) as m from t", "out", S)
    assert not lin.warnings
    assert edges(lin) == {("t.a", "out.a", "identity"), ("u.v", "out.m", "aggregation")}
    assert {("u.k", "filter"), ("t.a", "filter")} <= indirect(lin)


# ---- review 2026-12-11: regressions for bugs found by reading the engine


def test_union_maps_by_position_not_name() -> None:
    lin = analyze("select a, b from t union all select b, a from t", "out", S)
    assert edges(lin) == {
        ("t.a", "out.a", "identity"),
        ("t.b", "out.b", "identity"),
        ("t.b", "out.a", "identity"),
        ("t.a", "out.b", "identity"),
    }
    lin = analyze("select a as x from t union all select k from u", "out", S)
    assert edges(lin) == {("t.a", "out.x", "identity"), ("u.k", "out.x", "identity")}


def test_nested_union_keeps_every_branch() -> None:
    lin = analyze("select a from t union all select k from u union all select x from t", "out", S)
    assert edges(lin) == {("t.a", "out.a", "identity"), ("u.k", "out.a", "identity"), ("t.x", "out.a", "identity")}


def test_insert_without_column_list_uses_target_order() -> None:
    schema = S | {"tgt": {"p": "int", "q": "int"}}
    lin = analyze("insert into tgt select a, b from t", schema=schema)
    assert edges(lin) == {("t.a", "tgt.p", "identity"), ("t.b", "tgt.q", "identity")}


def test_merge_using_table_and_when_condition() -> None:
    sql = (
        "merge into tgt d using u s on d.k = s.k when matched and s.v <> 'x' then update set v = s.v "
        "when not matched then insert (k, v) values (s.k, upper(s.v))"
    )
    lin = analyze(sql, schema=S | {"tgt": {"k": "int", "v": "text"}})
    assert edges(lin) == {("u.v", "tgt.v", "transformation"), ("u.k", "tgt.k", "identity")}
    assert {("u.k", "join"), ("u.v", "filter")} <= indirect(lin)


def test_ctas_target_is_the_created_table() -> None:
    lin = analyze("create table out2 as select a from t", schema=S)
    assert lin.target == "out2" and edges(lin) == {("t.a", "out2.a", "identity")}
