"""
definitions.py  (Dagster)
-------------------------
WHAT IS DAGSTER?
    Dagster runs our pipeline on a schedule and shows it in a web page
    (http://localhost:3000). It thinks in "ASSETS": things the pipeline
    produces, like a CSV file, a BigQuery table or a dbt model. Each asset knows
    which assets it depends on, so Dagster draws the whole lineage graph:

        wfp_prices_csv ──> gcs/wfp_prices ──> raw/wfp_prices ──> stg_wfp_prices ──> ... ──> smart_score_latest

    Dagster does NOT transform anything itself. It decides WHAT runs and WHEN
    ("orchestration"). The Python scripts extract and load, dbt transforms.

WHERE THE DATA LIVES (Google Cloud)
    data lake:  Google Cloud Storage bucket  gs://<GCS_BUCKET>/raw/...
    warehouse:  BigQuery datasets raw, config, staging, intermediate, marts
    Settings and the key file path are in the .env file (see GCP_SETUP.md).

WHAT THE DAILY RUN DOES
    1. EXTRACT  (one asset per source, group "extract")
       Runs 00_check/check_for_updates.py <source>.
         exit 0  = new data  -> run that source's extract script -> "new"
         exit 99 = no change -> do nothing                        -> "unchanged"
         other   = error     -> try again later                   -> "failed"
    2. LAKE     (group "lake")
       If at least one source is "new", runs 02_load/01_upload_raw_to_gcs.py
       for the new sources: the CSVs go to the GCS bucket.
       If nothing is new, it does nothing, and Dagster SKIPS everything after.
    3. LOAD     (group "load")
       Runs 02_load/02_load_gcs_to_bigquery.py: BigQuery loads the newest
       CSVs from the bucket into the "raw" dataset.
    4. TRANSFORM (dbt models, group per folder: staging, intermediate, marts)
       "dbt build": seeds, models and tests. Each dbt model is its own asset.
    5. FINISH   (group "finish")
       save_update_state: after dbt succeeds, saves the version of every
       "new" source (check_for_updates.py <source> --save), so tomorrow it is
       "unchanged", and backs up data/state/last_seen.json to the bucket.
       If anything failed, nothing is saved and tomorrow retries.
       sources_ok: turns the run RED if a source check or extract failed, so
       you notice it (the other sources are still processed).

HOW TO RUN (see orchestration/README.md)
    double-click start_dagster.bat in the project folder, or from the
    project folder:  python -m dagster dev -f orchestration/definitions.py
"""

import os
import sys
import glob
import time
import shutil
import sysconfig
import subprocess

import dagster as dg
from dotenv import load_dotenv        # comes with Dagster
from dagster_dbt import DbtCliResource, DbtProject, dbt_assets

# ---------------------------------------------------------------------------
# STEP 1: Folders
# ---------------------------------------------------------------------------
ORCHESTRATION_FOLDER = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(ORCHESTRATION_FOLDER)
DBT_FOLDER = os.path.join(PROJECT, "03_transform_dbt")

# Use the same Python that runs Dagster for our scripts
PYTHON = sys.executable

# Secrets (like USDA_API_KEY) go in a file called ".env" in the project
# folder, one per line:   USDA_API_KEY=your-key
# load_dotenv puts them in os.environ, and our scripts inherit them.
# (.env is in .gitignore, so the key never goes to GitHub.)
load_dotenv(os.path.join(PROJECT, ".env"))

# In Google Cloud the USDA key comes from Secret Manager, which can add an
# invisible line break at the end. strip() removes spaces and line breaks.
if os.environ.get("USDA_API_KEY"):
    os.environ["USDA_API_KEY"] = os.environ["USDA_API_KEY"].strip()

# Google Cloud settings (also from .env). dbt runs inside 03_transform_dbt,
# so we turn the key file path into a FULL path that works from any folder.
GCP_KEYFILE = os.environ.get("GCP_KEYFILE", "secrets/gcp-key.json")
if not os.path.isabs(GCP_KEYFILE):
    GCP_KEYFILE = os.path.join(PROJECT, GCP_KEYFILE)
os.environ["GCP_KEYFILE"] = GCP_KEYFILE

# Find dbt.exe, because the Python "Scripts" folder may not be on the PATH.
# We look in 3 places, in this order:
#   1) the PATH
#   2) next to this python.exe (in a .venv, dbt.exe sits in .venv\Scripts)
#   3) the "user" Scripts folder (pip install --user), e.g.
#      C:\Users\you\AppData\Roaming\Python\Python314\Scripts
DBT_EXE = shutil.which("dbt")
if DBT_EXE is None:
    folders_to_try = [os.path.dirname(PYTHON)]
    if os.name == "nt":
        folders_to_try.append(sysconfig.get_path("scripts", "nt_user"))
    else:
        folders_to_try.append(sysconfig.get_path("scripts", "posix_user"))
    for folder in folders_to_try:
        for name in ["dbt.exe", "dbt"]:
            candidate = os.path.join(folder, name)
            if DBT_EXE is None and os.path.exists(candidate):
                DBT_EXE = candidate
if DBT_EXE is None:
    DBT_EXE = "dbt"   # last try; the error will say dbt was not found

# Settings like Airflow's "retries": how many tries and how long to wait
CHECK_TRIES = 2
EXTRACT_TRIES = 3
MINUTES_BETWEEN_TRIES = 5


# ---------------------------------------------------------------------------
# STEP 2: A small helper that runs one of our scripts and copies its prints
#         into the Dagster log. Returns 2 things: the script's exit code and
#         the end of its output (used in error messages).
# ---------------------------------------------------------------------------
def run_script(context, arguments):
    command = [PYTHON] + arguments
    context.log.info("Running: " + " ".join(arguments))
    result = subprocess.run(
        command,
        cwd=PROJECT,                 # scripts are always run from the project folder
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=dict(os.environ, PYTHONIOENCODING="utf-8"),
    )
    if result.stdout:
        context.log.info(result.stdout[-20000:])       # the last part is enough
    if result.stderr:
        context.log.warning(result.stderr[-20000:])
    # The last lines of the output: the error message is usually there
    last_lines = "\n".join((result.stdout + "\n" + result.stderr).strip().splitlines()[-15:])
    return result.returncode, last_lines


# ---------------------------------------------------------------------------
# STEP 3: The check -> extract logic, the same for every source:
#   a) ask 00_check/check_for_updates.py: exit 0 = new data, 99 = no change
#   b) only if new: run the extract script (up to 3 tries, 5 minutes apart)
#   Returns "new", "unchanged" or "failed".
# ---------------------------------------------------------------------------
def check_then_extract(context, source, extract_script):
    # a) Is there new data? (a website error gets a second try)
    for attempt in range(1, CHECK_TRIES + 1):
        check, output = run_script(context, ["00_check/check_for_updates.py", source])
        if check in (0, 99):
            break
        if attempt < CHECK_TRIES:
            context.log.warning("Check failed, trying again in " + str(MINUTES_BETWEEN_TRIES) + " minutes")
            time.sleep(MINUTES_BETWEEN_TRIES * 60)

    if check == 99:
        context.log.info("No new data for " + source)
        return "unchanged"
    if check != 0:
        context.log.error("The check for " + source + " failed:\n" + output)
        return "failed"

    # b) New data: download it
    for attempt in range(1, EXTRACT_TRIES + 1):
        code, output = run_script(context, [extract_script])
        if code == 0:
            return "new"
        if attempt < EXTRACT_TRIES:
            context.log.warning("Extract failed, trying again in " + str(MINUTES_BETWEEN_TRIES) + " minutes")
            time.sleep(MINUTES_BETWEEN_TRIES * 60)
    context.log.error("The extract for " + source + " failed " + str(EXTRACT_TRIES) + " times:\n" + output)
    return "failed"


# ---------------------------------------------------------------------------
# STEP 4: EXTRACT assets, one per source (group "extract").
#   Each returns its status word. Dagster stores it and passes it to the
#   load and finish assets below.
# ---------------------------------------------------------------------------
@dg.asset(group_name="extract", description="WFP food prices (HDX) -> data/raw/wfp_prices_latam_raw.csv")
def wfp_prices_csv(context) -> str:
    return check_then_extract(context, "wfp", "01_extract/01_extract_wfp_prices.py")


@dg.asset(group_name="extract", description="World Bank exchange rates -> data/raw/exchange_rates_latam_raw.csv")
def exchange_rates_csv(context) -> str:
    return check_then_extract(context, "fx", "01_extract/05_extract_exchange_rates.py")


@dg.asset(group_name="extract", description="USDA FoodData Central nutrients -> data/raw/usda_nutrients_raw.csv (needs USDA_API_KEY)")
def usda_nutrients_csv(context) -> str:
    # Without a key USDA allows only a few requests per hour ("DEMO_KEY"),
    # which is not enough for 23 foods. Stop early with a clear message.
    if not os.environ.get("USDA_API_KEY"):
        context.log.error("USDA_API_KEY is not set. Put  USDA_API_KEY=your-key  in the .env file "
                          "in the project folder, then restart Dagster. USDA is skipped today.")
        return "failed"
    return check_then_extract(context, "usda", "01_extract/04_extract_usda_nutrients.py")


@dg.asset(group_name="extract", description="World Bank malnutrition, GDP, poverty -> data/raw/worldbank_malnutrition_latam_raw.csv")
def worldbank_csv(context) -> str:
    return check_then_extract(context, "worldbank", "01_extract/03_extract_worldbank_malnutrition.py")


@dg.asset(group_name="extract", description="FAOSTAT Food Balance Sheets (new + historic) -> data/raw/faostat_fbs_*.csv")
def faostat_csv(context) -> str:
    # The extract script reuses ZIPs cached in data/raw/_downloads/. When FAO
    # publishes new files those ZIPs are old, so ask the check first and
    # delete them before extracting.
    check, output = run_script(context, ["00_check/check_for_updates.py", "faostat"])
    if check == 0:
        for old_zip in glob.glob(os.path.join(PROJECT, "data", "raw", "_downloads", "*.zip")):
            context.log.info("Deleting old cached ZIP: " + old_zip)
            os.remove(old_zip)
    return check_then_extract(context, "faostat", "01_extract/02_extract_faostat_food_balance.py")


# ---------------------------------------------------------------------------
# STEP 5: LAKE + LOAD (Google Cloud)
#   a) upload_raw_to_gcs: the CSVs of the "new" sources go to the bucket.
#      It produces one asset per raw table: gcs/wfp_prices, gcs/faostat_fbs...
#   b) load_raw_to_bigquery: BigQuery loads the newest CSVs from the bucket.
#      It produces raw/wfp_prices, raw/faostat_fbs... Those names are exactly
#      the dbt sources in 03_transform_dbt/models/staging/_sources.yml, so
#      Dagster connects them to the dbt models automatically.
#   Both are "multi assets": one step that produces several assets.
#   skippable=True: if no source is new, upload_raw_to_gcs produces nothing,
#   and Dagster then skips the load, dbt and the finish step.
# ---------------------------------------------------------------------------
all_extracts = ["wfp_prices_csv", "exchange_rates_csv", "usda_nutrients_csv", "faostat_csv", "worldbank_csv"]

# raw table name  ->  the extract asset that writes its CSV
raw_tables = {
    "wfp_prices": "wfp_prices_csv",
    "exchange_rates": "exchange_rates_csv",
    "usda_nutrients": "usda_nutrients_csv",
    "faostat_fbs": "faostat_csv",
    "faostat_fbs_historic": "faostat_csv",
    "worldbank_malnutrition": "worldbank_csv",
}

gcs_file_specs = [
    dg.AssetSpec(["gcs", table], deps=[extract], skippable=True, group_name="lake",
                 description="raw CSV in the bucket: raw/latest/ (+ a dated copy in raw/history/)")
    for table, extract in raw_tables.items()
]

raw_table_specs = [
    dg.AssetSpec(["raw", table], deps=[["gcs", table]], skippable=True, group_name="load",
                 description="BigQuery table raw." + table + " (all columns text)")
    for table in raw_tables
]


@dg.multi_asset(
    name="upload_raw_to_gcs",
    specs=gcs_file_specs,
    ins={name: dg.AssetIn(name) for name in all_extracts},   # receives the 5 status words
)
def upload_raw_to_gcs(context, wfp_prices_csv, exchange_rates_csv, usda_nutrients_csv, faostat_csv, worldbank_csv):
    statuses = {
        "wfp": wfp_prices_csv,
        "fx": exchange_rates_csv,
        "usda": usda_nutrients_csv,
        "faostat": faostat_csv,
        "worldbank": worldbank_csv,
    }
    context.log.info("Source status: " + str(statuses))

    new_sources = [source for source, status in statuses.items() if status == "new"]
    if len(new_sources) == 0:
        context.log.info("No source has new data: nothing to upload, BigQuery and dbt are skipped.")
        return   # produce nothing -> everything after is skipped

    code, output = run_script(context, ["02_load/01_upload_raw_to_gcs.py"] + new_sources)
    if code != 0:
        raise dg.Failure("Uploading the raw CSVs to Google Cloud Storage failed:\n" + output)

    # Every file in raw/latest/ is now the newest one
    for spec in gcs_file_specs:
        yield dg.MaterializeResult(asset_key=spec.key)


@dg.multi_asset(name="load_raw_to_bigquery", specs=raw_table_specs)
def load_raw_to_bigquery(context):
    code, output = run_script(context, ["02_load/02_load_gcs_to_bigquery.py"])
    if code != 0:
        raise dg.Failure("Loading the raw CSVs from GCS into BigQuery failed:\n" + output)

    # Tell Dagster every raw table is now up to date
    for spec in raw_table_specs:
        yield dg.MaterializeResult(asset_key=spec.key)


# ---------------------------------------------------------------------------
# STEP 6: TRANSFORM with dbt.
#   DbtProject points at our dbt folder. preparer.prepare() runs "dbt parse"
#   every time Dagster loads this file, which (re)creates
#   target/manifest.json: the list of every model, seed and test. So when you
#   add or change a model, click "Reload" in the Dagster page.
#   @dbt_assets turns each model into a Dagster asset, with the same lineage
#   you see in "dbt docs".
# ---------------------------------------------------------------------------
dbt_project = DbtProject(
    project_dir=DBT_FOLDER,
    profiles_dir=DBT_FOLDER,          # our profiles.yml lives in the dbt folder
    dbt_executable=DBT_EXE,
)
dbt_project.preparer.prepare(dbt_project)


@dbt_assets(manifest=dbt_project.manifest_path)
def smart_nutrition_dbt(context, dbt: DbtCliResource):
    # Same as typing "dbt build" in 03_transform_dbt. stream() reports each
    # model and test to Dagster as it finishes.
    yield from dbt.cli(["build"], context=context).stream()


# ---------------------------------------------------------------------------
# STEP 7: FINISH
# ---------------------------------------------------------------------------
@dg.asset(
    group_name="finish",
    deps=[smart_nutrition_dbt],                              # only after dbt worked
    ins={name: dg.AssetIn(name) for name in all_extracts},
    description="Saves the version of each source that had new data (data/state/last_seen.json)",
)
def save_update_state(context, wfp_prices_csv, exchange_rates_csv, usda_nutrients_csv, faostat_csv, worldbank_csv):
    statuses = {
        "wfp": wfp_prices_csv,
        "fx": exchange_rates_csv,
        "usda": usda_nutrients_csv,
        "faostat": faostat_csv,
        "worldbank": worldbank_csv,
    }
    saved = []
    for source, status in statuses.items():
        if status == "new":
            code, output = run_script(context, ["00_check/check_for_updates.py", source, "--save"])
            if code != 0:
                raise dg.Failure("Could not save the state of " + source + ":\n" + output)
            saved.append(source)
    context.log.info("Saved: " + str(saved))

    # Back up the state file to the bucket (a failed backup only gives a warning,
    # because the state is already saved on this PC)
    code, output = run_script(context, ["02_load/01_upload_raw_to_gcs.py", "state"])
    if code != 0:
        context.log.warning("Could not back up last_seen.json to the bucket:\n" + output)
    return dg.MaterializeResult(metadata={"sources_saved": ", ".join(saved)})


@dg.asset(
    group_name="finish",
    ins={name: dg.AssetIn(name) for name in all_extracts},
    description="Fails (red) if a source check or extract failed today",
)
def sources_ok(context, wfp_prices_csv, exchange_rates_csv, usda_nutrients_csv, faostat_csv, worldbank_csv):
    statuses = {
        "wfp": wfp_prices_csv,
        "fx": exchange_rates_csv,
        "usda": usda_nutrients_csv,
        "faostat": faostat_csv,
        "worldbank": worldbank_csv,
    }
    failed = [source for source, status in statuses.items() if status == "failed"]
    if failed:
        raise dg.Failure("These sources failed today (they will try again tomorrow): " + ", ".join(failed))
    return dg.MaterializeResult(metadata={"status": str(statuses)})


# ---------------------------------------------------------------------------
# STEP 8: The JOB (what to run) and the SCHEDULE (when)
# ---------------------------------------------------------------------------
daily_job = dg.define_asset_job(
    name="smart_nutrition_daily",
    selection=dg.AssetSelection.all(),
    description="Check every source, extract what changed, upload to GCS, load to BigQuery, dbt build, save state",
)

daily_schedule = dg.ScheduleDefinition(
    job=daily_job,
    cron_schedule="0 0 * * *",                  # every day at midnight
    execution_timezone="America/Guatemala",
    # OFF on your PC: the daily run now happens in Google Cloud (Cloud Run job,
    # see cloud/README.md). Running both would do the work twice. You can still
    # run everything by hand here with "Materialize all".
    default_status=dg.DefaultScheduleStatus.STOPPED,
)

# ---------------------------------------------------------------------------
# STEP 9: Everything Dagster should know about
# ---------------------------------------------------------------------------
defs = dg.Definitions(
    assets=[
        wfp_prices_csv, exchange_rates_csv, usda_nutrients_csv, faostat_csv, worldbank_csv,
        upload_raw_to_gcs, load_raw_to_bigquery,
        smart_nutrition_dbt,
        save_update_state, sources_ok,
    ],
    jobs=[daily_job],
    schedules=[daily_schedule],
    resources={"dbt": DbtCliResource(project_dir=dbt_project, profiles_dir=DBT_FOLDER, dbt_executable=DBT_EXE)},
)
