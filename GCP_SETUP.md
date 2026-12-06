# Google Cloud setup (one time, about 20 minutes)

After this, the pipeline keeps its data in Google Cloud:

```
01_extract  ->  data/raw/*.csv  ->  GCS bucket (data lake)  ->  BigQuery "raw"  ->  dbt  ->  BigQuery "marts"
               (on your PC)        raw/history/<date>/        (all text)                   (dashboard tables)
                                   raw/latest/
```

- **Google Cloud Storage (GCS)** is the **data lake**: cheap file storage. Every raw CSV is kept with its date, so you can always go back.
- **BigQuery** is the **warehouse**: a SQL database that runs in Google's servers. It replaces the DuckDB file. dbt now uses the **dbt-bigquery** adapter.
- A **service account** is a "robot user" for the pipeline. Its **key file** (a JSON file) is its password. The scripts use it to log in. It lives in `secrets/`, which is in `.gitignore`, so it never goes to GitHub.

You do steps 1 to 7 once. Copy each command into **PowerShell**, one block at a time.

---

## 1. Install the Google Cloud CLI (`gcloud`)

```powershell
winget install --id Google.CloudSDK -e
```

If `winget` isn't available, download the installer from https://cloud.google.com/sdk/docs/install#windows and run it with the default options.

**Close PowerShell and open a new one** (so it finds `gcloud`), then log in. A browser window opens; pick the Google account that has your credits:

```powershell
gcloud auth login
```

## 2. Create a project and connect your credits

A **project** is a box that holds everything (bucket, BigQuery, the robot user) and gets the bill. The project ID must be unique in all of Google Cloud, so add a few letters or numbers of your own.

```powershell
# Change "smart-nutrition-jm01" to your own ID (lowercase, numbers, dashes)
$PROJECT = "smart-nutrition-jm01"
gcloud projects create $PROJECT --name="Smart Nutrition"
gcloud config set project $PROJECT
```

Your credits live on a **billing account**. Find its ID and link it to the project:

```powershell
gcloud billing accounts list
# copy the ACCOUNT_ID it shows (looks like 0X0X0X-0X0X0X-0X0X0X), then:
gcloud billing projects link $PROJECT --billing-account=PASTE-ACCOUNT-ID-HERE
```

Turn on the two services we use:

```powershell
gcloud services enable storage.googleapis.com bigquery.googleapis.com
```

> If you already made a project in the web console, skip `projects create` and just set `$PROJECT` to its ID.

## 3. Create the bucket (the data lake)

Bucket names are unique worldwide too, so we use your project ID plus `-lake`. `us-central1` (Iowa) is one of the cheapest regions, and BigQuery will live in the same place. Keeping them together makes loading free and fast.

```powershell
$BUCKET = "$PROJECT-lake"
gcloud storage buckets create gs://$BUCKET --location=us-central1 --uniform-bucket-level-access --public-access-prevention
```

`--public-access-prevention` makes sure nothing in it can ever be made public by mistake.

## 4. Create the robot user (service account) and give it permissions

```powershell
$SA = "smart-nutrition-pipeline@$PROJECT.iam.gserviceaccount.com"
gcloud iam service-accounts create smart-nutrition-pipeline --display-name="Smart Nutrition pipeline"

# BigQuery: create datasets/tables and run queries
gcloud projects add-iam-policy-binding $PROJECT --member="serviceAccount:$SA" --role="roles/bigquery.dataEditor"
gcloud projects add-iam-policy-binding $PROJECT --member="serviceAccount:$SA" --role="roles/bigquery.jobUser"

# GCS: read and write files, but ONLY in our bucket
gcloud storage buckets add-iam-policy-binding gs://$BUCKET --member="serviceAccount:$SA" --role="roles/storage.objectAdmin"
```

Why these three? This is the **least privilege** rule: the robot gets only what the pipeline needs. Even if the key leaked, it couldn't touch anything else in your account.

If a command says the service account "does not exist", wait 30 seconds and run it again (new accounts take a moment to appear).

## 5. Download the key file into `secrets/`

```powershell
cd "C:\Users\tony_\Documents\Smart Nutrition GT"
mkdir secrets
gcloud iam service-accounts keys create secrets\gcp-key.json --iam-account=$SA
```

**Never** email this file, paste it in a chat or commit it. `.gitignore` already ignores `secrets/` and any `*-key.json`. If you think it leaked, delete it in the console (IAM > Service accounts > Keys) and make a new one.

## 6. Add the settings to `.env`

Open `.env` in the project folder (the file with your `USDA_API_KEY`) and fill in the Google lines. They are already there, empty. Use your own project ID:

```
GCP_PROJECT_ID=smart-nutrition-jm01
GCS_BUCKET=smart-nutrition-jm01-lake
GCP_LOCATION=us-central1
GCP_KEYFILE=secrets/gcp-key.json
```

`.env.example` shows the same layout without any secrets.

## 7. Install the new Python packages

`requirements.txt` swapped `dbt-duckdb` for `dbt-bigquery` and added the Google Cloud libraries.

```powershell
cd "C:\Users\tony_\Documents\Smart Nutrition GT"
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

---

## First run, by hand (so you see each step)

```powershell
cd "C:\Users\tony_\Documents\Smart Nutrition GT"
.venv\Scripts\activate

# L, part 1: CSVs from data/raw/ to the bucket (FAOSTAT is ~170 MB, give it a few minutes)
python 02_load/01_upload_raw_to_gcs.py

# L, part 2: BigQuery loads the CSVs from the bucket into dataset "raw"
python 02_load/02_load_gcs_to_bigquery.py

# T: dbt builds staging, intermediate and marts in BigQuery
cd 03_transform_dbt
$env:GCP_PROJECT_ID = "smart-nutrition-jm01"     # your project ID (dbt doesn't read .env; Dagster does)
dbt build --profiles-dir .
cd ..
```

`dbt build` should end with `PASS=51` (or close), the same as with DuckDB.

Then look at the result in the browser: https://console.cloud.google.com/bigquery. Pick your project on the left and you'll see the datasets `raw`, `config`, `staging`, `intermediate` and `marts`. Try:

```sql
SELECT * FROM marts.country_overview;
SELECT * FROM marts.guatemala_story;
```

And your files: https://console.cloud.google.com/storage/browser (open the bucket, then `raw/history/` and `raw/latest/`).

## After that: Dagster does it every day

Start Dagster like before (`start_dagster.bat`). The daily run is now:

```
<source>_csv (check + extract) -> upload_raw_to_gcs -> load_raw_to_bigquery -> dbt models -> save_update_state (+ backup of last_seen.json to the bucket)
```

Dagster reads `.env` itself, so you don't need `$env:GCP_PROJECT_ID` there.

## What it costs

Very little, and your credits cover it:

| What | Size | Price |
|---|---|---|
| GCS storage | ~0.3 GB per day with new data (the dated copies add up slowly) | ~$0.02 per GB per month |
| BigQuery storage | ~0.5 GB | first 10 GB per month free |
| BigQuery queries (`dbt build`) | a few GB per run | first 1 TB per month free |
| Loading CSVs into BigQuery | | free |

Tip: set a **budget alert** so you get an email if anything grows: https://console.cloud.google.com/billing > Budgets & alerts > Create budget (for example $5 per month).

## If something goes wrong

- **`key file not found`**: the key must be at `secrets\gcp-key.json` inside the project folder (step 5), or change `GCP_KEYFILE` in `.env`.
- **`403 ... does not have storage.objects.create`** (or `bigquery.jobs.create`): a permission from step 4 is missing. Run those commands again.
- **`404 ... bucket does not exist`**: check `GCS_BUCKET` in `.env` (just the name, without `gs://`).
- **`Env var required but not provided: 'GCP_PROJECT_ID'`** when running dbt by hand: run the `$env:GCP_PROJECT_ID = "..."` line first (it lasts until you close PowerShell).
- **`Dataset ... was not found in location`**: `GCP_LOCATION` must be the same for the bucket, the load script and dbt (`us-central1`).
- **Billing errors**: step 2's `billing projects link` wasn't done, or the credits are on another billing account.

## The old DuckDB version

`02_load/01_load_raw_to_duckdb.py` moved to `_old_version/02_load_duckdb/`. Your `data/warehouse/smart_nutrition.duckdb` file is still there and still opens in DBeaver, but the pipeline doesn't update it anymore.
