from _common import DSN, MARTS_READY, START
from airflow.sdk import dag, task


@dag(dag_id="estate_llm_descriptions", schedule=[MARTS_READY], start_date=START, catchup=False, tags=["estate"])
def estate_llm_descriptions() -> None:
    @task(task_id="describe_columns")
    def describe_columns() -> str:
        from estate.airflow_support import describe_columns as dc

        return dc(DSN)

    describe_columns()


estate_llm_descriptions()
