"""
01_upload_raw_to_gcs.py
-----------------------
WHAT THIS SCRIPT DOES  (first half of the "L" in ELT: the DATA LAKE)
    Copies the raw CSVs from data/raw/ to your Google Cloud Storage (GCS)
    bucket. GCS is a "data lake": cheap storage where raw files land exactly
    as they were downloaded, and are never changed.

    Every file is stored TWICE in the bucket:

        raw/history/2026-12-05/wfp_prices_latam_raw.csv   <- a dated copy, kept forever
        raw/latest/wfp_prices_latam_raw.csv               <- always the newest copy

    The dated copies let you go back in time ("what did WFP publish last
    month?"). The "latest" copies are what 02_load_gcs_to_bigquery.py loads
    into BigQuery.

HOW TO RUN (from the project folder)
    python 02_load/01_upload_raw_to_gcs.py              <- upload every source
    python 02_load/01_upload_raw_to_gcs.py wfp fx       <- only these sources
    python 02_load/01_upload_raw_to_gcs.py state        <- back up data/state/last_seen.json

    Sources: wfp, fx, usda, faostat, worldbank (the same names as 00_check).
    When you name sources, any raw file that is not in raw/latest/ yet is
    uploaded too, so BigQuery always finds all 6 files.

NEEDS (in the .env file in the project folder, see GCP_SETUP.md)
    GCP_PROJECT_ID=your-project-id
    GCS_BUCKET=your-bucket-name
    GCP_KEYFILE=secrets/gcp-key.json      (the service account key; not needed in Cloud Run)
"""

import os
import sys
import datetime

from dotenv import load_dotenv          # reads the .env file
from google.cloud import storage         # pip install google-cloud-storage

print("=" * 60)
print("UPLOAD: data/raw/*.csv -> Google Cloud Storage bucket")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Folders and settings from .env
# ---------------------------------------------------------------------------
script_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(script_folder)
raw_folder = os.path.join(project_folder, "data", "raw")
state_file = os.path.join(project_folder, "data", "state", "last_seen.json")

load_dotenv(os.path.join(project_folder, ".env"))
project_id = os.environ.get("GCP_PROJECT_ID", "")
bucket_name = os.environ.get("GCS_BUCKET", "")
key_file = os.environ.get("GCP_KEYFILE", "secrets/gcp-key.json")

# A relative key path is relative to the project folder
if not os.path.isabs(key_file):
    key_file = os.path.join(project_folder, key_file)

if project_id == "" or bucket_name == "":
    raise SystemExit("ERROR: put GCP_PROJECT_ID and GCS_BUCKET in the .env file (see GCP_SETUP.md)")
# On your PC we log in with the key file. In Google Cloud (Cloud Run) there is
# no key file: the job runs AS the service account, and the Google libraries
# find its login by themselves ("default credentials").
use_key_file = os.path.exists(key_file)
if use_key_file:
    print("Login: key file", key_file)
else:
    print("Login: no key file, using the default Google credentials (Cloud Run)")

# ---------------------------------------------------------------------------
# STEP 2: Which files belong to which source
# ---------------------------------------------------------------------------
files_per_source = {
    "wfp": ["wfp_prices_latam_raw.csv"],
    "fx": ["exchange_rates_latam_raw.csv"],
    "usda": ["usda_nutrients_raw.csv"],
    "faostat": ["faostat_fbs_latam_raw.csv", "faostat_fbs_historic_latam_raw.csv"],
    "worldbank": ["worldbank_malnutrition_latam_raw.csv"],
}

# Sources named on the command line (none = all of them)
asked = sys.argv[1:]
backup_state = "state" in asked
asked = [source for source in asked if source != "state"]
for source in asked:
    if source not in files_per_source:
        raise SystemExit("ERROR: unknown source '" + source + "'. Use: " + ", ".join(files_per_source) + ", state")
if len(asked) == 0 and not backup_state:
    asked = list(files_per_source.keys())

# ---------------------------------------------------------------------------
# STEP 3: Connect to the bucket (key file on your PC, default login in the cloud)
# ---------------------------------------------------------------------------
if use_key_file:
    client = storage.Client.from_service_account_json(key_file, project=project_id)
else:
    client = storage.Client(project=project_id)
bucket = client.bucket(bucket_name)
today = datetime.date.today().isoformat()          # e.g. 2026-12-05
print("Bucket: gs://" + bucket_name)

# ---------------------------------------------------------------------------
# STEP 4: Decide which files to upload
#   a) the files of the sources asked for
#   b) plus any raw file that is missing from raw/latest/ (first run)
# ---------------------------------------------------------------------------
files_to_upload = []
for source in asked:
    files_to_upload = files_to_upload + files_per_source[source]

if len(asked) > 0:
    for source, file_names in files_per_source.items():
        for file_name in file_names:
            already_there = bucket.blob("raw/latest/" + file_name).exists()
            if not already_there and file_name not in files_to_upload:
                print("   raw/latest/" + file_name + " is missing in the bucket, uploading it too")
                files_to_upload.append(file_name)

# ---------------------------------------------------------------------------
# STEP 5: Upload each file to raw/history/<today>/, then copy it to raw/latest/
#   copy_blob happens INSIDE Google's servers, so a big file is only sent
#   over your internet once.
# ---------------------------------------------------------------------------
missing = []
for file_name in files_to_upload:
    local_path = os.path.join(raw_folder, file_name)
    if not os.path.exists(local_path):
        print("   MISSING", file_name, "(run its extract script first)")
        missing.append(file_name)
        continue

    size_mb = os.path.getsize(local_path) / 1024 / 1024
    history_name = "raw/history/" + today + "/" + file_name
    blob = bucket.blob(history_name)
    blob.chunk_size = 8 * 1024 * 1024        # send big files in 8 MB pieces (more reliable)
    blob.upload_from_filename(local_path, content_type="text/csv", timeout=600)
    bucket.copy_blob(blob, bucket, "raw/latest/" + file_name, timeout=600)
    print("   uploaded " + file_name + " (" + str(round(size_mb, 1)) + " MB) -> " + history_name + " + raw/latest/")

# ---------------------------------------------------------------------------
# STEP 6: Back up the update state (which version of each source we have)
# ---------------------------------------------------------------------------
if backup_state:
    if os.path.exists(state_file):
        bucket.blob("state/last_seen.json").upload_from_filename(state_file, content_type="application/json")
        bucket.blob("state/history/" + today + "/last_seen.json").upload_from_filename(state_file, content_type="application/json")
        print("   backed up data/state/last_seen.json -> state/last_seen.json")
    else:
        print("   no data/state/last_seen.json yet, nothing to back up")

# ---------------------------------------------------------------------------
# STEP 7: Fail loudly if a raw file is missing
# ---------------------------------------------------------------------------
if len(missing) > 0:
    raise SystemExit("ERROR: missing raw files: " + ", ".join(missing))

print("\nDone. Next step: python 02_load/02_load_gcs_to_bigquery.py")
