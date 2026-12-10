"""Throwaway smoke Dag: one task per OpenLineage coverage class (see estate/spec/pipelines.yaml ol_coverage tags)."""
from __future__ import annotations
import pendulum
from airflow.sdk import DAG
from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator
from airflow.providers.standard.operators.bash import BashOperator
from airflow.providers.standard.operators.python import PythonOperator

CONN = "estate_pg"

def py_blackbox():
    # Deliberate black box: raw psycopg2, no Airflow hook.
    import psycopg2
    c = psycopg2.connect(host="tsmoke-pg", user="smoke", password="smoke", dbname="estate")
    cur = c.cursor()
    cur.execute("select id, name from public.smoke_src")
    rows = cur.fetchall()
    cur.execute("drop table if exists public.smoke_py_out")
    cur.execute("create table public.smoke_py_out (id int, name_u text)")
    cur.executemany("insert into public.smoke_py_out values (%s,%s)", [(i, n.upper()) for i, n in rows])
    c.commit(); c.close()

def py_hook():
    # Same job through PostgresHook so hook-level lineage can be captured.
    from airflow.providers.postgres.hooks.postgres import PostgresHook
    h = PostgresHook(postgres_conn_id=CONN)
    rows = h.get_records("select id, name from public.smoke_src")
    h.run("drop table if exists public.smoke_hook_out")
    h.run("create table public.smoke_hook_out (id int, name_u text)")
    for i, n in rows:
        h.run("insert into public.smoke_hook_out values (%s,%s)", parameters=(i, n.upper()))

with DAG("smoke_ol", start_date=pendulum.datetime(2026, 1, 1), schedule=None, catchup=False) as dag:
    sql_task = SQLExecuteQueryOperator(
        task_id="sql_supported", conn_id=CONN,
        sql=[
            "drop table if exists public.smoke_src",
            "create table public.smoke_src (id int, name text)",
            "insert into public.smoke_src values (1,'a'),(2,'b')",
            "drop table if exists public.smoke_sql_out",
            "create table public.smoke_sql_out as select id, upper(name) as name_u from public.smoke_src",
        ],
    )
    bb = PythonOperator(task_id="python_black_box", python_callable=py_blackbox)
    hk = PythonOperator(task_id="python_hook", python_callable=py_hook)
    sh = BashOperator(task_id="bash_task", bash_command="echo hello")
    sql_task >> [bb, hk] >> sh
