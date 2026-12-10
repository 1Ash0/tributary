# Data card: airflow-example-dags
Status: RETRIEVED and mined (M0).

- Source URL: https://github.com/apache/airflow (retrieved paths at tag 3.4.0: `airflow-core/src/airflow/example_dags/`, `providers/*/src/airflow/providers/*/example_dags/`, `providers/*/tests/system/`)
- License / terms (quote the clause that permits this use): **Apache-2.0**, LICENSE file read 2026-11-30 ("Apache License Version 2.0, January 2004"). Apache-2.0 permits use, reproduction and distribution with the license and NOTICE preserved and changes stated.
- Retrieved on: 2026-11-30, sparse blobless shallow clone of tag 3.4.0 into `raw/corpus/airflow-examples/` (core `example_dags`, provider `example_dags` and provider `tests/system` folders, plus LICENSE and NOTICE; 895 files, about 12 MB; gitignored).
- Version / commit: use the tag matching the pinned release **apache-airflow 3.4.0** (ADR-002); commit hash recorded below. Provider example Dags come from the provider versions in `docs/pins/airflow-env.txt`.
- Identity: commit `619a787ac81e8b7c8a9102fc78e3f0b00625d04e` (tag 3.4.0). Provider system tests are included because recent Airflow keeps provider example Dags there.
- Tier: T1 corpus (real code, used for operator usage patterns; not annotated lineage)
- Schema (table, column, type, key, nullable): not applicable (code). Output: `data/corpus/operator_mix_airflow_examples.json` (counts and file paths only).
- Counts (`data/corpus/operator_mix_airflow_examples.json`, AST static call sites): 761 Python files, 513 Dag-defining files, 524 `DAG(...)` calls plus 36 `@dag`; 1,024 distinct operator and sensor names, 2,877 call sites. Top: BashOperator 174, GCSDeleteBucketOperator 95, GCSCreateBucketOperator 94, EmptyOperator 81, SQLExecuteQueryOperator 64, OpenLineageTestOperator 62, PythonOperator 59. About 48% of call sites are cloud-provider operators (GCS, S3, BigQuery, Dataproc, EKS, GKE, Redshift, Athena and similar). Decorators: `@task` 526, `@task.bash` 11, `@task.branch` 7. Dynamic mapping calls 33; Asset or Dataset uses 72; 68 files mention openlineage. `HITLOperator` 4, `ApprovalOperator` 2 (import path `airflow.providers.standard.operators.hitl`); `LLMOperator` and `AgentOperator` 0.
- Null-rate bounds: not applicable
- Known biases and gaps: the provider system tests are mostly cloud create/delete test scaffolding, which inflates GCS, S3 and EKS counts; example Dags are documentation demos, not production usage; they over-represent provider showcases and under-represent custom Python. This is why the GitLab corpus was meant to weight the mix (see `gitlab-analytics`, now unavailable; Cal-ITP replaced it).
- Allowed uses: operator mix, realistic usage patterns for the Estate generator.
- Forbidden uses: presenting as measurements of real-world usage.
