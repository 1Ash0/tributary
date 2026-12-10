from datetime import timedelta

from _common import DSN, MARTS_READY, START
from airflow.providers.standard.operators.hitl import ApprovalOperator
from airflow.sdk import dag, task


@dag(dag_id="estate_review_approval", schedule=[MARTS_READY], start_date=START, catchup=False, tags=["estate"])
def estate_review_approval() -> None:
    @task(task_id="draft_kpi_summary")
    def draft_kpi_summary() -> str:
        from estate.airflow_support import draft_kpi_summary as draft

        return draft(DSN)

    # Waits for a human in the Airflow UI. With nobody there it resolves to the safe default, Reject, after
    # 5 minutes, without failing the run (ADR-018): an unattended run must never record a fake approval.
    approve = ApprovalOperator(
        task_id="approve_kpi_summary",
        subject="Approve the monthly KPI summary draft?",
        body="Draft written to datasets/out/kpi_summary_draft.md",
        defaults="Reject",
        response_timeout=timedelta(minutes=5),
        fail_on_reject=False,
    )
    draft_kpi_summary() >> approve


estate_review_approval()
