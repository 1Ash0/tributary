from _common import DBT, DBT_ARGS, MARTS_READY, PII_CUSTOMERS_READY, PII_SELLERS_READY, START
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import dag


@dag(
    dag_id="estate_dbt_build",
    schedule=[PII_CUSTOMERS_READY, PII_SELLERS_READY],  # waits for both
    start_date=START,
    catchup=False,
    tags=["estate"],
)
def estate_dbt_build() -> None:
    staging = BashOperator(task_id="dbt_build_staging", bash_command=f"{DBT} build --select staging {DBT_ARGS}")
    marts = BashOperator(
        task_id="dbt_build_marts", bash_command=f"{DBT} build --select marts {DBT_ARGS}", outlets=[MARTS_READY]
    )
    staging >> marts


estate_dbt_build()
