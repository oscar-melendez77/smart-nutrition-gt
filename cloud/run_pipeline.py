"""
run_pipeline.py  (runs INSIDE Google Cloud, as a Cloud Run job)
--------------------------------------------------------------
WHAT THIS SCRIPT DOES
    Cloud Scheduler starts the Cloud Run job every day at midnight
    (Guatemala time). The job starts a fresh container (a small Linux
    computer with our code, see Dockerfile) and runs this script:

        1. download data/state/last_seen.json from the bucket
           (a new container starts EMPTY, so it doesn't know what was
           already processed yesterday; the bucket remembers it)
        2. run the same Dagster job as on your PC, once:
           check -> extract -> upload to GCS -> load to BigQuery -> dbt -> save state
           (save_update_state uploads last_seen.json back to the bucket)
        3. exit with Dagster's result: 0 = OK, anything else = failed
           (Cloud Run then shows the run as failed, and you see the logs
           in Cloud Logging)

    When the job ends, the container is thrown away. Everything that matters
    is in the bucket and in BigQuery.

    There is no key file in the cloud: the job runs AS the service account
    smart-nutrition-pipeline, so the Google libraries log in by themselves.

HOW TO RUN
    You don't run it by hand. The Dockerfile starts it. To test the cloud
    job now:  gcloud run jobs execute smart-nutrition-daily --region us-central1
"""

import os
import sys
import subprocess

from google.cloud import storage

print("=" * 60)
print("SMART NUTRITION: daily run in Google Cloud")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Folders and settings (Cloud Run sets these environment variables)
# ---------------------------------------------------------------------------
script_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(script_folder)
state_folder = os.path.join(project_folder, "data", "state")
os.makedirs(state_folder, exist_ok=True)
os.makedirs(os.path.join(project_folder, "data", "raw"), exist_ok=True)

project_id = os.environ.get("GCP_PROJECT_ID", "")
bucket_name = os.environ.get("GCS_BUCKET", "")
if project_id == "" or bucket_name == "":
    raise SystemExit("ERROR: GCP_PROJECT_ID and GCS_BUCKET must be set on the Cloud Run job")

# ---------------------------------------------------------------------------
# STEP 2: Download the update state from the bucket
#   No state in the bucket yet = first cloud run: every source counts as new.
# ---------------------------------------------------------------------------
client = storage.Client(project=project_id)
state_blob = client.bucket(bucket_name).blob("state/last_seen.json")
if state_blob.exists():
    state_blob.download_to_filename(os.path.join(state_folder, "last_seen.json"))
    print("Downloaded state/last_seen.json from gs://" + bucket_name)
else:
    print("No state/last_seen.json in the bucket yet: every source counts as new today")

# ---------------------------------------------------------------------------
# STEP 3: Run the Dagster job once (the same definitions.py as on your PC)
# ---------------------------------------------------------------------------
command = [
    sys.executable, "-m", "dagster", "job", "execute",
    "-f", "orchestration/definitions.py",
    "-j", "smart_nutrition_daily",
]
print("Running:", " ".join(command[1:]))
result = subprocess.run(command, cwd=project_folder)

# ---------------------------------------------------------------------------
# STEP 4: Report the result to Cloud Run
# ---------------------------------------------------------------------------
if result.returncode == 0:
    print("Pipeline finished OK")
else:
    print("Pipeline FAILED (exit code " + str(result.returncode) + "). Look at the logs above.")
sys.exit(result.returncode)
