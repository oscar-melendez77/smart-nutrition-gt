"""
02_load_gcs_to_bigquery.py
--------------------------
WHAT THIS SCRIPT DOES  (second half of the "L" in ELT: the WAREHOUSE)
    Loads the newest raw CSVs from the bucket (raw/latest/) into BigQuery,
    AS IS, in a dataset called "raw":

        gs://<bucket>/raw/latest/wfp_prices_latam_raw.csv  ->  raw.wfp_prices
        gs://<bucket>/raw/latest/exchange_rates_latam_raw.csv -> raw.exchange_rates
        ...

    (A BigQuery "dataset" is like a schema: a folder of tables.)

    No cleaning happens here. Every column is loaded as STRING (text), so a
    strange value can never make the load fail. dbt (03_transform_dbt/)
    then reads these raw tables and does ALL the cleaning with SQL.

    BigQuery reads the files straight from GCS (nothing goes through your
    PC), and load jobs are free. Tables are REPLACED on every run
    (WRITE_TRUNCATE), so running it twice never creates duplicates.

    Column names are made BigQuery-friendly: lowercase, and anything that is
    not a letter or number becomes "_".  "Item Code" -> item_code

HOW TO RUN (from the project folder, after 01_upload_raw_to_gcs.py)
    python 02_load/02_load_gcs_to_bigquery.py

NEEDS (in .env, see GCP_SETUP.md): GCP_PROJECT_ID, GCS_BUCKET, GCP_KEYFILE,
    and optionally GCP_LOCATION (default us-central1).
"""

import os
import re
import csv

from dotenv import load_dotenv
from google.cloud import bigquery, storage   # pip install google-cloud-bigquery google-cloud-storage

print("=" * 60)
print("LOAD: gs://<bucket>/raw/latest/*.csv -> BigQuery dataset 'raw'")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Settings from .env
# ---------------------------------------------------------------------------
script_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(script_folder)

load_dotenv(os.path.join(project_folder, ".env"))
project_id = os.environ.get("GCP_PROJECT_ID", "")
bucket_name = os.environ.get("GCS_BUCKET", "")
location = os.environ.get("GCP_LOCATION", "us-central1")
key_file = os.environ.get("GCP_KEYFILE", "secrets/gcp-key.json")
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

# raw CSV file name  ->  table name inside the "raw" dataset
# (these table names are listed again in 03_transform_dbt/models/staging/_sources.yml)
files_to_load = {
    "wfp_prices_latam_raw.csv": "wfp_prices",
    "exchange_rates_latam_raw.csv": "exchange_rates",
    "faostat_fbs_latam_raw.csv": "faostat_fbs",
    "faostat_fbs_historic_latam_raw.csv": "faostat_fbs_historic",
    "worldbank_malnutrition_latam_raw.csv": "worldbank_malnutrition",
    "usda_nutrients_raw.csv": "usda_nutrients",
}

# ---------------------------------------------------------------------------
# STEP 2: Connect to BigQuery and GCS, and create the "raw" dataset if needed
# ---------------------------------------------------------------------------
if use_key_file:
    bq = bigquery.Client.from_service_account_json(key_file, project=project_id, location=location)
    gcs = storage.Client.from_service_account_json(key_file, project=project_id)
else:
    bq = bigquery.Client(project=project_id, location=location)
    gcs = storage.Client(project=project_id)
bucket = gcs.bucket(bucket_name)

dataset = bigquery.Dataset(project_id + ".raw")
dataset.location = location
bq.create_dataset(dataset, exists_ok=True)
print("Project:", project_id, "| dataset: raw | location:", location)

# ---------------------------------------------------------------------------
# STEP 3: Load each file
# ---------------------------------------------------------------------------
missing = []
for file_name, table_name in files_to_load.items():
    blob = bucket.blob("raw/latest/" + file_name)
    if not blob.exists():
        print("   MISSING gs://" + bucket_name + "/raw/latest/" + file_name + " (run 01_upload_raw_to_gcs.py first)")
        missing.append(file_name)
        continue

    # 3a) Read ONLY the first line of the file (the header) from GCS,
    #     to know the column names. The rest of the file stays in the cloud.
    first_bytes = blob.download_as_bytes(start=0, end=65535)
    first_line = first_bytes.decode("utf-8-sig", errors="replace").splitlines()[0]
    header = next(csv.reader([first_line]))

    # 3b) BigQuery-friendly column names: "Item Code" -> item_code
    columns = []
    for name in header:
        clean = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
        if clean == "" or clean[0].isdigit():
            clean = "col_" + clean
        while clean in columns:              # never two columns with the same name
            clean = clean + "_2"
        columns.append(clean)

    # 3c) The schema: every column is STRING (like all_varchar in DuckDB)
    schema = [bigquery.SchemaField(column, "STRING") for column in columns]

    # 3d) The load job. BigQuery reads the file directly from the bucket.
    job_config = bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.CSV,
        schema=schema,
        skip_leading_rows=1,                       # the header line
        write_disposition="WRITE_TRUNCATE",        # replace the table
        allow_quoted_newlines=True,                # text with line breaks inside quotes
        quote_character='"',
        encoding="UTF-8",
    )
    uri = "gs://" + bucket_name + "/raw/latest/" + file_name
    table_id = project_id + ".raw." + table_name
    job = bq.load_table_from_uri(uri, table_id, job_config=job_config)
    job.result()                                   # wait until it is finished (raises on error)

    row_count = bq.get_table(table_id).num_rows
    print("   loaded raw." + table_name, "->", row_count, "rows,", len(columns), "columns")

# ---------------------------------------------------------------------------
# STEP 4: Fail loudly if something is missing, because dbt needs every table
# ---------------------------------------------------------------------------
if len(missing) > 0:
    raise SystemExit("ERROR: missing files in the bucket: " + ", ".join(missing))

print("\nDone. Next step: cd 03_transform_dbt  and run  dbt build")
