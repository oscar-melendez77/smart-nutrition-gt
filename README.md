# Smart Nutrition Latin America (featured story: Guatemala)

A data pipeline that combines **food prices**, **nutrients** and **malnutrition**
statistics for every Latin American country. It answers the question: *which
local foods give the most nutrition per US dollar, and how does that relate to
child malnutrition?* Guatemala, which has the highest child stunting rate in the
region, is the featured story. The dashboard lets you filter by country or see all of Latin America.

**All money values in the project are shown in US dollars (USD).**

**Live dashboard:** https://smart-nutrition-dashboard-198121447070.us-central1.run.app

## How it runs

```
GitHub (this repo)
   │  push to main
   ▼
GitHub Actions ──keyless login (Workload Identity)──▶ Google Cloud
   ├─ deploy-pipeline.yml  ─▶ Cloud Run job  "smart-nutrition-daily"
   │                            ▲ started every night 00:00 Guatemala by Cloud Scheduler
   │                            │ extract ─▶ GCS (lake) ─▶ BigQuery ─▶ dbt (marts)
   └─ deploy-dashboard.yml ─▶ Cloud Run service "smart-nutrition-dashboard" (Streamlit)
                                reads the BigQuery marts
```

Change code on your PC, `git push`, and GitHub rebuilds and redeploys what changed.
No keys are stored in GitHub. Data is not stored in git: it lives in the GCS bucket and BigQuery.

**Stack:** Python · Google Cloud Storage · BigQuery · dbt · Dagster · Cloud Run · Cloud Scheduler · Streamlit · Plotly · GitHub Actions

The pipeline is **ELT** on **Google Cloud**: Python **E**xtracts each source to
CSV, the raw CSVs are **L**oaded untouched into a **GCS bucket** (the data lake)
and from there into **BigQuery** (the warehouse), and **dbt** does every
**T**ransform with SQL inside BigQuery. Dagster runs it all every day.
One-time Google Cloud setup: **`GCP_SETUP.md`**.

## Folder layout (one folder per pipeline stage)

```
Smart Nutrition GT/
├── README.md                  <- you are here
├── GCP_SETUP.md                <- one-time Google Cloud setup (project, bucket, key)
├── requirements.txt           <- Python packages to install
├── .env.example               <- the settings .env needs (copy to .env, never commit .env)
├── secrets/gcp-key.json       <- Google service account key (you create it; ignored by Git)
├── config/
│   ├── latam_countries.csv    <- the list of countries (edit to add/remove)
│   ├── commodity_mapping.csv  <- rules: WFP commodity name -> USDA food (dbt seed)
│   └── usda_foods.csv         <- the staple foods and their pinned USDA IDs
├── 00_check/                  <- STAGE 0: "does this source have new data?"
├── 01_extract/                <- STAGE 1 (E): download raw data (5 scripts)
├── 02_load/                   <- STAGE 2 (L): data/raw/*.csv -> GCS bucket -> BigQuery dataset "raw"
├── 03_transform_dbt/          <- STAGE 3 (T): dbt project (dbt-bigquery), SQL models + tests
│   ├── models/staging/        <-   1 model per raw table: types, names
│   ├── models/intermediate/   <-   USD conversion, kg units, commodity mapping
│   └── models/marts/          <-   final tables: smart score, country overview...
├── orchestration/             <- Dagster: checks every day, runs the stages only when a source changed
│   └── definitions.py
├── 04_dashboard/              <- STAGE 4: Streamlit dashboard (app.py), deployed to Cloud Run
├── .github/workflows/         <- GitHub Actions: auto-deploy pipeline + dashboard on push
├── start_dagster.bat          <- double-click to open Dagster at http://localhost:3000
├── _old_version/              <- archive: old scripts, pandas transforms, Airflow, the DuckDB load
└── data/
    ├── raw/                   <- written by 01_extract (never edit by hand)
    │   └── _downloads/        <- FAOSTAT ZIP cache
    ├── warehouse/             <- smart_nutrition.duckdb (the old local warehouse, no longer updated)
    └── state/last_seen.json   <- last version processed per source (by 00_check)
```

## Stage 1: Extract

| Script | Source | Countries | API key? | Output in `data/raw/` |
|---|---|---|---|---|
| `01_extract_wfp_prices.py` | WFP food prices (via HDX) | every LatAm country WFP tracks | No | `wfp_prices_latam_raw.csv` |
| `02_extract_faostat_food_balance.py` | FAOSTAT Food Balance Sheets (bulk ZIP) | all 20 | No | `faostat_fbs_latam_raw.csv`, `faostat_fbs_historic_latam_raw.csv` |
| `03_extract_worldbank_malnutrition.py` | World Bank (stunting, wasting, anemia, undernourishment, GDP per capita in USD, poverty, population) | all 20 + LatAm average | No | `worldbank_malnutrition_latam_raw.csv` |
| `04_extract_usda_nutrients.py` | USDA FoodData Central (nutrients per 100 g) | not country-specific | **Yes, free** | `usda_nutrients_raw.csv` |
| `05_extract_exchange_rates.py` | World Bank official exchange rate + PPP | all 20 | No | `exchange_rates_latam_raw.csv` |

Every output has an `iso3` column (GTM, MEX, BRA...), so later you can join the
tables and filter by country.

### How USD works in this project
- **WFP prices** already come with a `usdprice` column next to the local `price`.
- **World Bank** money indicators use codes ending in `.CD` (current US$).
- **FAOSTAT** and **USDA** are quantities (kcal, grams), not money.
- **Exchange rates** (script 05) convert anything else: `usd = local_value / lcu_per_usd`.

## Setup (Windows, one time)

Open PowerShell in the project folder:

```powershell
cd "C:\Users\tony_\Documents\Smart Nutrition GT"
python -m venv .venv                # create a private Python environment
.venv\Scripts\activate              # turn it on (you'll see (.venv) in the prompt)
pip install -r requirements.txt     # installs requests, pandas, Google Cloud libraries, dbt and Dagster
```

If `activate` gives a "running scripts is disabled" error, run this once and try again:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

### USDA API key (only for script 04)
1. Sign up at https://fdc.nal.usda.gov/api-key-signup. The key arrives by email.
2. `setx USDA_API_KEY "paste-your-key-here"`
3. Close and reopen PowerShell, then activate `.venv` again.

Alternative: paste the key in `MY_API_KEY = ""` at the top of script 04. If you do that, don't upload the file to GitHub.

For Dagster, put the key in a `.env` file in the project folder instead (one line: `USDA_API_KEY=your-key`). See `orchestration/README.md`.

## Run stage 1

Always run from the project folder:

```powershell
python 01_extract/01_extract_wfp_prices.py
python 01_extract/02_extract_faostat_food_balance.py
python 01_extract/03_extract_worldbank_malnutrition.py
python 01_extract/04_extract_usda_nutrients.py
python 01_extract/05_extract_exchange_rates.py
```

Each script prints what it's doing and a small preview, so you can check the data makes sense.

Notes:
- **Script 01** lists which countries WFP covers and which it doesn't. Not every country has WFP price data.
- **Script 02** downloads two large ZIPs with every country in the world. The first run takes a few minutes, and later runs reuse the cached ZIPs.
- **Script 04** prints the top 5 USDA matches per food. Check that match 1 is the food you mean, and change the search words if it isn't.
- **Venezuela**: the official exchange rate is unreliable, so use WFP's `usdprice` there.

## Stage 2: Load the raw data into Google Cloud

Do `GCP_SETUP.md` once first.

```powershell
python 02_load/01_upload_raw_to_gcs.py      # data/raw/*.csv -> gs://<bucket>/raw/history/<date>/ and raw/latest/
python 02_load/02_load_gcs_to_bigquery.py   # raw/latest/*.csv -> BigQuery dataset "raw"
```

The bucket is the **data lake**: every raw file is kept with its date. BigQuery then loads the newest files into a dataset called `raw` (`raw.wfp_prices`, `raw.faostat_fbs`...). Nothing is cleaned here: every column is loaded as text, and dbt does the rest.

## Stage 3: Transform with dbt

```powershell
cd 03_transform_dbt
$env:GCP_PROJECT_ID = "your-project-id"   # dbt doesn't read .env (Dagster does)
dbt build --profiles-dir .
cd ..
```

`dbt build` loads the config CSVs as seeds, runs every SQL model in order (staging, then intermediate, then marts) and runs every test. The final tables are in the BigQuery dataset `marts`, for example `marts.smart_score_latest`, `marts.country_overview` and `marts.guatemala_story`.

See `03_transform_dbt/README.md` for what each model does and how the smart score is calculated.

## Running everything with Dagster (automatic, daily)

Dagster runs all the stages in the right order, retries a step if a website fails, and shows each run in a web page. It's a normal Python package, so it runs directly on Windows (no Docker). Details are in `orchestration/README.md`.

### How the daily run works
Every day at midnight (Guatemala time), Dagster first runs `00_check/check_for_updates.py` for each source. It asks the source only *when* it last changed, without downloading the data:

| Source | What we check |
|---|---|
| WFP prices | HDX "last modified" date of each country's price file |
| FAOSTAT | "Last-Modified" date and size of the two bulk ZIP files |
| World Bank | "last updated" date of each indicator |
| Exchange rates | "last updated" date of the two exchange-rate indicators |
| USDA | publication date of each food in `config/usda_foods.csv` |

```
<source>_csv (check + extract) --> upload_raw_to_gcs --> load_raw_to_bigquery --> dbt models --> save_update_state
                                                                                              \-> sources_ok
```

Only the sources with new data are extracted. If at least one source is new, Dagster uploads the new CSVs to the bucket, loads them into BigQuery and runs `dbt build`. If nothing is new, the load does nothing and dbt is skipped. After dbt succeeds, `save_update_state` saves the new version of each changed source in `data/state/last_seen.json`. If a run fails, nothing is saved, so the next day tries again. If one website is down, the other sources are still processed, and `sources_ok` turns the run red so you notice.

You can run a check by hand too:
```powershell
python 00_check/check_for_updates.py wfp
```
To force everything to run again, delete `data/state/last_seen.json`.

### Start Dagster
Double-click **`start_dagster.bat`** in the project folder, or in PowerShell:
```powershell
cd "C:\Users\tony_\Documents\Smart Nutrition GT"
.venv\Scripts\activate
$env:DAGSTER_HOME = "$PWD\.dagster_home"
python -m dagster dev -f orchestration/definitions.py
```
Then open **http://localhost:3000**. The daily schedule runs only while this window is open. Press Ctrl+C to stop.

## Why these sources
- **WFP / HDX**: market prices of staple foods, monthly, per market. This is the "per dollar" part.
- **FAOSTAT Food Balance Sheets**: food available per person per day (kcal, protein, fat) since 1961.
- **World Bank**: comparable stunting and malnutrition numbers from DHS/ENSMI and UNICEF-WHO estimates, plus GDP and poverty. No registration needed.
- **USDA FoodData Central**: nutrients per 100 g. This is the "nutrition" part.

Not included yet:
- **DHS microdata** (stunting by department or region) needs an approved account at dhsprogram.com.
- **INCAP** (Central American food composition table) is a manual PDF/Excel download. It's useful later for local foods USDA doesn't have.

