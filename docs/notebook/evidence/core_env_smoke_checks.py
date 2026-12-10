import importlib, importlib.metadata as md, sys, tempfile, os, json
print("python", sys.version.split()[0])
pins = [l.strip() for l in open("E:/tributary/docs/pins/core-env.txt") if "==" in l and not l.startswith("#")]
bad = []
for l in pins:
    n, v = l.split("==")
    try:
        got = md.version(n)
        if got != v: bad.append((n, v, got))
    except md.PackageNotFoundError:
        bad.append((n, v, "MISSING"))
print("pinned packages:", len(pins), "mismatches:", bad or "none")
# 1 import the main libs
for m in ["pyiceberg","duckdb","sqlglot","faker","pandera","ollama","mcp","temporalio","numpy","scipy","statsmodels","opentelemetry.sdk","sqllineage","openlineage.client","psycopg","pyarrow","pydantic"]:
    importlib.import_module(m)
print("imports ok")
# 2 Faker determinism across two processes-equivalent runs
from faker import Faker
def run():
    f = Faker("pt_BR"); Faker.seed(20260101); f.seed_instance(20260101)
    return [(f.name(), f.email(), f.phone_number(), f.street_address()) for _ in range(5)]
a, b = run(), run()
print("faker deterministic in-process:", a == b, "| sample name:", a[0][0])
# 3 sqlglot qualify + column lineage on a Postgres statement with a CTE that shadows a table
import sqlglot
from sqlglot.lineage import lineage
sql = """with fct_orders as (select customer_unique_id, order_id from mart.fct_orders where counts_for_gmv = 1)
select customer_unique_id, count(distinct order_id) as orders_count from fct_orders group by 1"""
schema = {"mart": {"fct_orders": {"customer_unique_id": "text", "order_id": "text", "counts_for_gmv": "int"}}}
node = lineage("orders_count", sql, schema=schema, dialect="postgres")
leaves = []
def walk(n):
    if not n.downstream: leaves.append(n.name)
    for d in n.downstream: walk(d)
walk(node); print("sqlglot lineage orders_count ->", leaves)
# 4 Iceberg: SQLite catalog, append, read, snapshots
import pyarrow as pa
from pyiceberg.catalog.sql import SqlCatalog
d = tempfile.mkdtemp(prefix="ice_")
cat = SqlCatalog("t", uri=f"sqlite:///{d}/cat.db", warehouse=f"file://{d}/wh")
cat.create_namespace("meta")
sch = pa.schema([("entity_id", pa.string()), ("recorded_at", pa.timestamp("us")), ("provenance", pa.string())])
tbl = cat.create_table("meta.entities", schema=sch)
import datetime as dt
tbl.append(pa.Table.from_pylist([{"entity_id": "x", "recorded_at": dt.datetime(2026,11,29), "provenance": "declared"}], schema=sch))
tbl.append(pa.Table.from_pylist([{"entity_id": "y", "recorded_at": dt.datetime(2026,11,30), "provenance": "parsed-sql"}], schema=sch))
snaps = tbl.snapshots()
first = tbl.scan(snapshot_id=snaps[0].snapshot_id).to_arrow().num_rows
print("iceberg snapshots:", len(snaps), "rows now:", tbl.scan().to_arrow().num_rows, "rows at first snapshot (time travel):", first)
# 5 DuckDB reads the raw Olist file; row count matches the card
import duckdb
n = duckdb.sql("select count(*) from read_csv('E:/tributary/raw/olist/olist_orders_dataset.csv')").fetchall()[0][0]
print("duckdb", duckdb.__version__, "orders rows:", n, "(card: 99441)")
# 6 pandera schema check on orders
import pandera.pandas as pa2, pandas as pd
df = duckdb.sql("select order_id, order_status from read_csv('E:/tributary/raw/olist/olist_orders_dataset.csv')").df()
s = pa2.DataFrameSchema({"order_id": pa2.Column(str, unique=True), "order_status": pa2.Column(str, pa2.Check.isin(["delivered","shipped","canceled","unavailable","invoiced","processing","created","approved"]))})
s.validate(df); print("pandera ok on", len(df), "rows")
# 7 OpenLineage client builds a valid event
from openlineage.client.event_v2 import RunEvent, RunState, Run, Job
import uuid
e = RunEvent(eventType=RunState.START, eventTime="2026-11-29T00:00:00Z", run=Run(runId=str(uuid.uuid4())), job=Job(namespace="t", name="j"), producer="https://example.invalid/tributary")
print("openlineage event ok:", e.eventType)
# 8 sqllineage
from sqllineage.runner import LineageRunner
r = LineageRunner("insert into b select id from a")
print("sqllineage:", [str(t) for t in r.source_tables], "->", [str(t) for t in r.target_tables])
