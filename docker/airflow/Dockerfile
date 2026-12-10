# Tributary Airflow image (M1 slice 5, ADR-018). Base pinned by digest (docs/pins/images.txt).
# Adds only: Faker at the pii.yaml pin (into Airflow's env), and dbt in its own venv from docs/pins/dbt-env.txt,
# so Airflow's verified pins (docs/pins/airflow-env.txt) are untouched; tools/setup_env re-checks them.
FROM apache/airflow:3.4.0-python3.13@sha256:a8d9d19c563c768b2bc605ef26440f28a9164ea886064e99c599b057432ff572
COPY docs/pins/dbt-env.txt /tmp/dbt-env.txt
RUN pip install --no-cache-dir --no-deps "faker==40.63.0" \
 && python -m venv /home/airflow/dbt-venv \
 && /home/airflow/dbt-venv/bin/pip install --no-cache-dir --no-deps -r /tmp/dbt-env.txt \
 && /home/airflow/dbt-venv/bin/dbt --version
