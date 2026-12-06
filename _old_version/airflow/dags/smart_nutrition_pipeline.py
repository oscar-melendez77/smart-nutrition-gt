"""
smart_nutrition_pipeline.py  (Airflow DAG)
------------------------------------------
WHAT IS A DAG?
    A DAG ("directed acyclic graph") is Airflow's word for a pipeline:
    a list of tasks plus the ORDER they must run in. Airflow reads this file,
    shows the pipeline in its web UI, and runs it on a schedule.

THIS PIPELINE IS "ELT"
    E  Extract   Python scripts download each source to data/raw/*.csv
    L  Load      02_load/01_load_raw_to_duckdb.py copies the raw CSVs into
                 DuckDB (schema "raw"), untouched
    T  Transform dbt (03_transform_dbt/) cleans and joins everything with SQL:
                 staging -> intermediate -> marts
    Airflow does NOT transform anything itself. It only decides WHAT runs and
    WHEN (it "orchestrates").

WHAT THIS DAG DOES (every day)
    For EACH source it first asks "is there new data?"
    (00_check/check_for_updates.py). Only if the answer is yes does it run
    that source's extract. Unchanged sources are marked "skipped" (pink in
    the UI), so most days the run takes a few seconds.

    check_wfp       -> extract_wfp       --+
    check_fx        -> extract_fx        --+
    check_usda      -> extract_usda      --+--> load_raw --> dbt_build --> save_<source>
    check_faostat   -> extract_faostat   --+                               (one per source
    check_worldbank -> extract_worldbank --+                                that had new data)

    After dbt build succeeds, each source that had new data runs its check
    script again with --save, to remember "this version is processed".
    If dbt fails, nothing is saved, so tomorrow's run tries again.

HOW "SKIP" WORKS
    The check script ends with exit code 99 when nothing changed.
    BashOperator treats exit code 99 as "skip this task", and Airflow then
    also skips the tasks after it (default rule: run only if everything
    before succeeded).
    load_raw uses the rule "all_done_min_one_success": wait until every
    extract is finished (succeeded, skipped OR failed) and run if at least one
    succeeded. So if one website is down, the other sources still get loaded
    and transformed; the failed one simply tries again tomorrow.
    save_<source> waits for BOTH its extract and dbt_build, so it is skipped
    when its extract was skipped.
"""

from datetime import datetime, timedelta

from airflow.sdk import DAG
from airflow.providers.standard.operators.bash import BashOperator

# The project folder inside the Docker container (see docker-compose.yaml)
PROJECT = "/opt/airflow/project"
GO = "cd " + PROJECT + " && "          # every command starts in the project folder
CHECK = "python 00_check/check_for_updates.py "

# dbt is installed in its own virtual environment (see airflow/Dockerfile)
DBT = "/home/airflow/dbt_venv/bin/dbt"
DBT_FOLDER = PROJECT + "/03_transform_dbt"

# Settings shared by every task:
#   retries     -> if a website fails, try again up to 2 more times
#   retry_delay -> wait 5 minutes between tries
default_args = {
    "owner": "josue",
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
}

# Rule for load_raw: wait for every extract to finish, then run if at least
# one of them succeeded (even if another one failed)
RUN_IF_ANY_EXTRACT_WORKED = "all_done_min_one_success"

with DAG(
    dag_id="smart_nutrition_pipeline",
    description="Daily ELT: check each source, extract what changed, load raw to DuckDB, transform with dbt",
    schedule="@daily",                  # every day at midnight
    start_date=datetime(2026, 12, 1),
    catchup=False,                      # don't run all the past days
    max_active_runs=1,                  # never two runs at the same time
    default_args=default_args,
    tags=["smart-nutrition", "dbt"],
) as dag:

    # -----------------------------------------------------------------------
    # STAGE 0: CHECK each source for new data (exit 99 = skip)
    # -----------------------------------------------------------------------
    check_wfp = BashOperator(task_id="check_wfp", bash_command=GO + CHECK + "wfp", retries=1)
    check_fx = BashOperator(task_id="check_fx", bash_command=GO + CHECK + "fx", retries=1)
    check_usda = BashOperator(task_id="check_usda", bash_command=GO + CHECK + "usda", retries=1)
    check_faostat = BashOperator(task_id="check_faostat", bash_command=GO + CHECK + "faostat", retries=1)
    check_worldbank = BashOperator(task_id="check_worldbank", bash_command=GO + CHECK + "worldbank", retries=1)

    # -----------------------------------------------------------------------
    # STAGE 1: EXTRACT (only runs when its check said "new data")
    # -----------------------------------------------------------------------
    extract_wfp = BashOperator(
        task_id="extract_wfp_prices",
        bash_command=GO + "python 01_extract/01_extract_wfp_prices.py",
    )
    extract_faostat = BashOperator(
        task_id="extract_faostat",
        # When FAO publishes new files we must NOT reuse the cached ZIPs,
        # so delete them first (the "|| true" means: fine if none exist).
        bash_command=GO + "rm -f data/raw/_downloads/*.zip || true; python 01_extract/02_extract_faostat_food_balance.py",
        execution_timeout=timedelta(hours=1),
    )
    extract_worldbank = BashOperator(
        task_id="extract_worldbank",
        bash_command=GO + "python 01_extract/03_extract_worldbank_malnutrition.py",
    )
    extract_usda = BashOperator(
        task_id="extract_usda",
        bash_command=GO + "python 01_extract/04_extract_usda_nutrients.py",
    )
    extract_fx = BashOperator(
        task_id="extract_exchange_rates",
        bash_command=GO + "python 01_extract/05_extract_exchange_rates.py",
    )

    # -----------------------------------------------------------------------
    # STAGE 2: LOAD every raw CSV into DuckDB (schema "raw"), as is.
    #          Runs if at least one extract worked. Takes a few seconds.
    # -----------------------------------------------------------------------
    load_raw = BashOperator(
        task_id="load_raw_to_duckdb",
        bash_command=GO + "python 02_load/01_load_raw_to_duckdb.py",
        trigger_rule=RUN_IF_ANY_EXTRACT_WORKED,
    )

    # -----------------------------------------------------------------------
    # STAGE 3: TRANSFORM with dbt.
    #   "dbt build" = load the seeds (config CSVs), run every model in order
    #   (staging -> intermediate -> marts) and run every test.
    #   If a test fails, the models after it are skipped and the task is red.
    # -----------------------------------------------------------------------
    dbt_build = BashOperator(
        task_id="dbt_build",
        bash_command="cd " + DBT_FOLDER + " && " + DBT + " build",
        retries=0,                     # a SQL or test error won't fix itself
    )

    # -----------------------------------------------------------------------
    # STAGE 4: SAVE each source's version as "processed"
    #   One task per source. It runs only if its extract ran AND dbt passed.
    # -----------------------------------------------------------------------
    save_wfp = BashOperator(task_id="save_wfp", bash_command=GO + CHECK + "wfp --save")
    save_fx = BashOperator(task_id="save_fx", bash_command=GO + CHECK + "fx --save")
    save_usda = BashOperator(task_id="save_usda", bash_command=GO + CHECK + "usda --save")
    save_faostat = BashOperator(task_id="save_faostat", bash_command=GO + CHECK + "faostat --save")
    save_worldbank = BashOperator(task_id="save_worldbank", bash_command=GO + CHECK + "worldbank --save")

    # -----------------------------------------------------------------------
    # THE ORDER. "a >> b" means "run b after a".
    # -----------------------------------------------------------------------
    check_wfp >> extract_wfp
    check_fx >> extract_fx
    check_usda >> extract_usda
    check_faostat >> extract_faostat
    check_worldbank >> extract_worldbank

    [extract_wfp, extract_fx, extract_usda, extract_faostat, extract_worldbank] >> load_raw
    load_raw >> dbt_build

    [extract_wfp, dbt_build] >> save_wfp
    [extract_fx, dbt_build] >> save_fx
    [extract_usda, dbt_build] >> save_usda
    [extract_faostat, dbt_build] >> save_faostat
    [extract_worldbank, dbt_build] >> save_worldbank
