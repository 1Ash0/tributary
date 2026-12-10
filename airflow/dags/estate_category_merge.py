from _common import MARTS_READY, START
from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator
from airflow.sdk import dag, task

from estate.airflow_support import CONN_ID
from estate.sql import statements


@dag(dag_id="estate_category_merge", schedule=[MARTS_READY], start_date=START, catchup=False, tags=["estate"])
def estate_category_merge() -> None:
    SQLExecuteQueryOperator(task_id="merge_category_daily", conn_id=CONN_ID, sql=statements("merge_category_daily"))
    snapshot = SQLExecuteQueryOperator(task_id="snapshot_kpis", conn_id=CONN_ID, sql=statements("snapshot_kpis"))

    @task(task_id="log_row_counts")
    def log_row_counts() -> int:
        from estate.airflow_support import log_row_counts_with_hook

        return log_row_counts_with_hook()

    # log_row_counts writes its own table (D7), so order only matters for readability of runs.
    snapshot >> log_row_counts()


estate_category_merge()
