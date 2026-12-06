# ---------------------------------------------------------------------------
# Our own Airflow image = the official one + the packages our pipeline needs.
# docker compose builds it automatically the first time (and after you change
# this file, with: docker compose up -d --build).
# ---------------------------------------------------------------------------
FROM apache/airflow:3.1.7

# 1) Packages for our Python scripts (check, extract, load).
#    "apache-airflow==..." is repeated so pip never changes Airflow's version.
RUN pip install --no-cache-dir \
    "apache-airflow==${AIRFLOW_VERSION}" \
    pandas \
    requests \
    "duckdb==2.0.1"

# 2) dbt in its OWN virtual environment.
#    dbt and Airflow both depend on many packages and their versions clash,
#    so dbt lives apart in /home/airflow/dbt_venv. The DAG calls it as
#    /home/airflow/dbt_venv/bin/dbt
#    duckdb has the SAME version in both places, so both can open the file.
#    Versions are pinned so Docker and your PC (requirements.txt) run the
#    exact same dbt.
RUN python -m venv /home/airflow/dbt_venv \
 && /home/airflow/dbt_venv/bin/pip install --no-cache-dir \
    "dbt-core==1.12.8" \
    "dbt-duckdb==1.11.1" \
    "duckdb==2.0.1"
