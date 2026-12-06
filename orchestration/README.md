# orchestration (Dagster)

Dagster runs the whole pipeline every day and shows it in a web page. Everything is in **`definitions.py`**. Dagster doesn't transform anything itself: the Python scripts extract and load, and dbt transforms.

## One-time setup (Windows, Python 3.14)
Dagster supports Python 3.11 to 3.14. A virtual environment (`.venv`) keeps all the tools together and avoids the "Scripts folder is not on the PATH" problem. Open PowerShell:

```powershell
cd "C:\Users\tony_\Documents\Smart Nutrition GT"
py -3.14 -m venv .venv                         # create the environment (once)
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

This installs Dagster, the Dagster web page, dagster-dbt, dbt (with dbt-bigquery) and the Google Cloud libraries into `.venv`. If `py` isn't found, use the full path to your Python 3.14 `python.exe` instead of `py -3.14`.

**USDA key (required)**: create a file called **`.env`** in the project folder (next to `requirements.txt`) with one line:
```
USDA_API_KEY=paste-your-key-here
```
The same file holds the Google Cloud settings (`GCP_PROJECT_ID`, `GCS_BUCKET`, `GCP_LOCATION`, `GCP_KEYFILE`); see `../GCP_SETUP.md` and `../.env.example`. Dagster reads it when it starts and passes it to the scripts and to dbt. `.env` is in `.gitignore`, so the key never goes to GitHub. Without a key, the USDA step stops with a clear error, because USDA's shared "DEMO_KEY" only allows a few requests per hour. Get a free key at https://fdc.nal.usda.gov/api-key-signup.

## Start it
Double-click **`start_dagster.bat`** in the project folder, then open **http://localhost:3000**.

Or in PowerShell:
```powershell
cd "C:\Users\tony_\Documents\Smart Nutrition GT"
$env:DAGSTER_HOME = "$PWD\.dagster_home"
.venv\Scripts\python.exe -m dagster dev -f orchestration/definitions.py
```
`DAGSTER_HOME` is where Dagster keeps the run history and the schedule. Without it, history is lost when you close the window. The `.dagster_home` folder must exist; `start_dagster.bat` creates it for you.

The daily schedule (midnight, Guatemala time) only runs **while that window is open**. It starts switched on.

## Using the web page
- **Assets > View lineage**: the whole graph, from `wfp_prices_csv` to `gcs/wfp_prices` to `raw/wfp_prices` to `stg_wfp_prices` and on to `smart_score_latest`. Groups: `extract`, `lake`, `load`, the dbt folders, and `finish`.
- **Run everything now**: Jobs > `smart_nutrition_daily` > Materialize all (or Launchpad > Launch run).
- **Run only dbt**: in the lineage, select the dbt assets and click **Materialize selected**.
- **Logs**: click a run, then a step. You see the same prints as when you run a script by hand.
- **Changed a dbt model?** Click **Reload definitions** (Deployment tab, or the reload button) so Dagster runs `dbt parse` again.

## What each step does
| Asset | Group | What it does |
|---|---|---|
| `wfp_prices_csv`, `exchange_rates_csv`, `usda_nutrients_csv`, `faostat_csv`, `worldbank_csv` | extract | `00_check/check_for_updates.py <source>`. Only if there's new data, runs the extract script (3 tries, 5 minutes apart). Returns `new`, `unchanged` or `failed`. |
| `gcs/...` (6 files) | lake | If any source is `new`: `02_load/01_upload_raw_to_gcs.py <new sources>` uploads those CSVs to the bucket. If none is new it does nothing, and everything after is **skipped**. |
| `raw/...` (6 tables) | load | `02_load/02_load_gcs_to_bigquery.py`: BigQuery loads the newest CSVs from the bucket into dataset `raw`. |
| dbt models, seeds, tests | staging, intermediate, marts... | `dbt build` in `03_transform_dbt`, in BigQuery. Each model is its own asset. |
| `save_update_state` | finish | After dbt worked: `check_for_updates.py <source> --save` for every `new` source. It saves the version the morning check saw (`data/state/pending_<source>.txt`), without asking the website again. Then it backs up `last_seen.json` to the bucket. |
| `sources_ok` | finish | Turns the run **red** if a source failed today. The other sources were still processed, and the failed one tries again tomorrow. |

## If something goes wrong
- **A step is red**: click it. The error message ends with the last lines the script printed.
- **"USDA_API_KEY is not set"**: see "USDA key" above, then close and restart Dagster.
- **`No module named dagster`**: you're using a Python without the packages. Use `.venv\Scripts\python.exe` (or `start_dagster.bat`).
- **dbt not found**: `definitions.py` looks for `dbt.exe` on the PATH, next to `python.exe`, and in your user Scripts folder (`%APPDATA%\Python\Python314\Scripts`). Installing into `.venv` fixes it.
- **Port 3000 in use**: add `-p 3001` at the end of the `dagster dev` command and open http://localhost:3001.
- **Google Cloud errors** (`key file not found`, `403`, `404 bucket`) in the lake, load or dbt step: see "If something goes wrong" in `../GCP_SETUP.md`.
