from _common import RAW_LOADED, START
from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import dag

from estate.airflow_support import CONN_ID, checksum_command, copy_raw_statements, create_raw_statements


@dag(dag_id="estate_ingest", schedule=None, start_date=START, catchup=False, tags=["estate"])
def estate_ingest() -> None:
    verify = BashOperator(task_id="verify_checksums", bash_command=checksum_command())
    create = SQLExecuteQueryOperator(task_id="create_raw_tables", conn_id=CONN_ID, sql=create_raw_statements())
    copy = SQLExecuteQueryOperator(task_id="copy_raw", conn_id=CONN_ID, sql=copy_raw_statements(), outlets=[RAW_LOADED])
    verify >> create >> copy


estate_ingest()
