from _common import PII_CUSTOMERS_READY, PII_SELLERS_READY, RAW_LOADED, SQLALCHEMY_URL, START
from airflow.sdk import dag, task


@dag(dag_id="estate_pii_injection", schedule=[RAW_LOADED], start_date=START, catchup=False, tags=["estate"])
def estate_pii_injection() -> None:
    @task(task_id="inject_customers", outlets=[PII_CUSTOMERS_READY])
    def inject_customers() -> int:
        from estate.airflow_support import inject_with_sqlalchemy

        return inject_with_sqlalchemy(SQLALCHEMY_URL)

    @task(task_id="inject_sellers", outlets=[PII_SELLERS_READY])
    def inject_sellers() -> int:
        from estate.airflow_support import inject_with_hook

        return inject_with_hook()

    inject_customers()
    inject_sellers()


estate_pii_injection()
