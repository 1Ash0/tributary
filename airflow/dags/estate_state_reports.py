from typing import Any

from _common import DSN, MARTS_READY, START
from airflow.sdk import BaseOperator, dag, task


class KpiManifestOperator(BaseOperator):
    """Custom operator with no OpenLineage methods: it reads a mart through its own connection and writes a file,
    so lineage is expected to report nothing (custom-operator)."""

    def execute(self, context: Any) -> str:
        from estate.airflow_support import write_state_manifest

        return write_state_manifest(DSN)


@dag(dag_id="estate_state_reports", schedule=[MARTS_READY], start_date=START, catchup=False, tags=["estate"])
def estate_state_reports() -> None:
    @task(task_id="list_states")
    def list_states() -> list[str]:
        from estate.airflow_support import list_states as ls

        return ls(DSN)

    @task(task_id="report_state")
    def report_state(state: str) -> str:
        from estate.airflow_support import write_state_report

        return write_state_report(DSN, state)

    reports = report_state.expand(state=list_states())
    reports >> KpiManifestOperator(task_id="write_state_manifest")


estate_state_reports()
