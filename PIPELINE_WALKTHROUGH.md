# Smart Nutrition pipeline: a walkthrough of every file

This guide follows the pipeline **in the order things run**, from double-clicking `start_dagster.bat` to the final tables your dashboard reads. Each file gets four parts: **what it does**, **in / out**, **how it works** (the technical part) and **why it's built this way**.

```
start_dagster.bat
  └─ orchestration/definitions.py  (Dagster: decides WHAT runs and WHEN)
       ├─ 1. CHECK      00_check/check_for_updates.py         "is there new data?"
       ├─ 2. EXTRACT    01_extract/01..05_*.py                 websites -> data/raw/*.csv
       ├─ 3. LAKE       02_load/01_upload_raw_to_gcs.py        data/raw/*.csv -> GCS bucket (Google Cloud Storage)
       ├─ 3b. LOAD      02_load/02_load_gcs_to_bigquery.py     bucket -> BigQuery dataset "raw"
       ├─ 4. TRANSFORM  03_transform_dbt/ (dbt build)          raw -> staging -> intermediate -> marts (in BigQuery)
       └─ 5. FINISH     save state (00_check --save) + sources_ok
```

The big idea is **ELT**: **E**xtract the data, **L**oad it untouched into a database, then **T**ransform it inside the database with SQL. The older style is ETL, where you clean the data in Python before loading it. ELT keeps a raw copy you can always go back to, and puts all the business rules in one place (dbt) where they can be tested.

Since Dec 5 the data lives in **Google Cloud**: the raw CSVs in a **GCS bucket** (the data lake) and every table in **BigQuery** (the warehouse). Setup steps are in `GCP_SETUP.md`.

---

## Part 0: Files that are read before anything runs

### `requirements.txt`
- **What:** the list of Python packages, with exact versions.
- **How:** `pip install -r requirements.txt` installs them into `.venv`. Pinning versions (`dbt-core==1.12.8`) means your PC and any future machine run exactly the same code.
- **The packages:**
  - `requests`: talks to websites and APIs (HTTP).
  - `pandas`: tables in Python. Only the extract scripts use it now.
  - `google-cloud-storage`, `google-cloud-bigquery`: Google's libraries to upload files to the bucket and run BigQuery load jobs.
  - `dbt-core` + `dbt-bigquery`: dbt, plus its "adapter" that teaches dbt how to talk to BigQuery.
  - `dagster`, `dagster-webserver`, `dagster-dbt`: the orchestrator, its web page, and its dbt integration.

### `.venv/` (virtual environment)
- **What:** a private copy of Python with only this project's packages.
- **Why:** projects don't fight over package versions, and every tool (`python.exe`, `dbt.exe`, `dagster`) sits together in `.venv\Scripts`. That's why the "Scripts folder is not on the PATH" problem goes away.

### `.env`
- **What:** secrets and settings, one per line: `USDA_API_KEY=...`, `GCP_PROJECT_ID=...`, `GCS_BUCKET=...`, `GCP_LOCATION=...`, `GCP_KEYFILE=secrets/gcp-key.json`. `.env.example` shows the layout without secrets.
- **How:** `definitions.py` calls `load_dotenv()`, which copies each line into the **environment variables** of the running program. Every script Dagster starts inherits them, and script 04 reads the key with `os.environ.get("USDA_API_KEY")`.
- **Why:** keys never live in code, and `.env` is in `.gitignore`, so they never reach GitHub.

### `.gitignore`
- **What:** the files Git must never upload: `.venv/`, `.env`, `secrets/` (the Google key file), `.dagster_home/`, the old DuckDB file, dbt's `target/` and `logs/`, and the downloaded ZIPs.
- **Why:** they're either secret, huge, or rebuilt automatically.

### `config/` (settings as data, not code)
| File | Used by | What it holds |
|---|---|---|
| `latam_countries.csv` | check, extracts 01-03 and 05 | the 20 countries: `iso3`, name, FAOSTAT name, HDX dataset name. Each source names countries differently ("Bolivia (Plurinational State of)"), so this file translates. |
| `usda_foods.csv` | check, extract 04, dbt seed | the 23 staple foods, the USDA search words, and the pinned `fdc_id` (USDA's id for one exact food) |
| `commodity_mapping.csv` | dbt seed | rules `priority,pattern,usda_food` that match WFP names ("Beans (red)") to USDA foods |

**Why config files:** you change *what* the pipeline covers by editing a CSV, without touching code.

---

## Part 1: Starting the orchestrator

### `start_dagster.bat`
- **What:** a Windows batch file. Double-click it to start Dagster.
- **How, step by step:**
  1. `cd /d "%~dp0"`: `%~dp0` means "the folder this .bat file is in", so it always runs from the project folder.
  2. `set DAGSTER_HOME=...\.dagster_home`: where Dagster keeps run history, logs and the schedule state. Without it, history is lost when you close the window.
  3. It picks a Python: `.venv\Scripts\python.exe` if it exists, otherwise `py -3`.
  4. `python -m dagster dev -f orchestration\definitions.py`: the `-m` runs the dagster package through Python, so the PATH doesn't matter.
- **`dagster dev` starts 3 things:** the **web server** (http://localhost:3000), the **daemon** (wakes the schedule at midnight) and a **code server** (loads `definitions.py`).

### `orchestration/definitions.py`
This is the "brain". Dagster loads it once at start-up (and again when you click Reload).

- **Assets, the key Dagster concept:** an asset is *something the pipeline produces* (a CSV, a table, a dbt model). You write a function decorated with `@dg.asset`, and Dagster:
  - draws it in the lineage graph;
  - works out the order from the dependencies (`deps=`, `ins=`);
  - records every time it's "materialized" (produced), with logs and metadata.

  This is different from Airflow, which thinks in *tasks* ("run this command"). Dagster thinks in *data* ("this table exists and is up to date").
- **STEP 1, folders and tools:**
  - `PROJECT` is computed from the file's own location, so nothing is hard-coded.
  - `PYTHON = sys.executable` means the scripts use the same Python as Dagster (the `.venv` one).
  - Finding `dbt.exe`: it looks on the PATH, then next to `python.exe`, then in the user Scripts folder. That's why it works even when PATH is wrong.
  - `load_dotenv(PROJECT/.env)` loads your USDA key.
- **STEP 2, `run_script()`:** runs `python <script>` with `subprocess.run(..., cwd=PROJECT, capture_output=True)`.
  - **subprocess** means "start another program and wait for it".
  - It captures what the script prints and copies it into the Dagster log, so a step's log shows the same prints you'd see in PowerShell.
  - It returns the **exit code** plus the last 15 lines of output. An exit code is the number a program ends with: 0 means OK, anything else means a problem. Error messages include those last lines.
- **STEP 3, `check_then_extract()`:** the same logic for every source.
  1. Run the check. It gets 2 tries, because a website can hiccup.
  2. Exit code 99 → return `"unchanged"`. Exit code 0 → run the extract, with up to 3 tries 5 minutes apart. Anything else → `"failed"`.
  3. It returns a **status word**: `new`, `unchanged` or `failed`.
- **STEP 4, the 5 extract assets** (`wfp_prices_csv` and the others): each one calls `check_then_extract`.
  - **USDA:** stops early if there's no API key.
  - **FAOSTAT:** deletes the cached ZIPs first when FAO has published new files.
  - Each **returns** its status word. Dagster's **IO manager** saves that return value to disk (pickled, in `.dagster_home/storage`) and hands it to the assets that ask for it with `ins=`. That's how data moves between steps.
- **STEP 5, `upload_raw_to_gcs` and `load_raw_to_bigquery`:** two **multi-assets**, meaning functions that each produce several assets.
  - `upload_raw_to_gcs` receives all 5 status words and runs `01_upload_raw_to_gcs.py` with the `new` sources. It produces `gcs/wfp_prices`, `gcs/faostat_fbs`... (the files in the bucket).
  - If none is `new`, it **yields nothing**. Because the specs are `skippable=True`, Dagster then **skips** everything downstream (BigQuery load, dbt, save). That's how "nothing changed → do nothing" works.
  - `load_raw_to_bigquery` runs `02_load_gcs_to_bigquery.py` and produces `raw/wfp_prices`, ... Those names are exactly the dbt *sources*, so Dagster joins the graph automatically: CSV → bucket file → raw table → dbt models.
- **STEP 6, dbt:**
  - `DbtProject(...)` points at `03_transform_dbt`.
  - `preparer.prepare()` runs `dbt parse`, which writes `target/manifest.json`. The manifest is dbt's own map of every model, seed, test and dependency.
  - `@dbt_assets(manifest=...)` reads that map and creates **one Dagster asset per dbt model**.
  - The function body is just `dbt.cli(["build"]).stream()`, which runs `dbt build` and reports each model and test to Dagster as it finishes.
- **STEP 7, finish:**
  - `save_update_state` depends on the dbt assets, so it only runs if dbt succeeded. It runs `check_for_updates.py <source> --save` for each `new` source.
  - `sources_ok` raises `dg.Failure` (red) if any source `failed`, so you notice. The other sources were still processed.
- **STEP 8, job and schedule:**
  - A **job** is *what* to run: `AssetSelection.all()`.
  - A **schedule** is *when*: `cron_schedule="0 0 * * *"`, in Guatemala's time zone. Cron format is minute, hour, day, month, weekday, so `0 0 * * *` means 00:00 every day.
  - `default_status=RUNNING` means the schedule is on from the start.
- **STEP 9, `Definitions(...)`:** the one object Dagster looks for. It lists the assets, jobs, schedules and **resources** (shared tools; here, the dbt CLI).

**Why this design:** the checks keep daily runs cheap (seconds when nothing changed). Statuses instead of exceptions let one broken website not block the others. Saving state only after dbt succeeds means a failed day is simply retried tomorrow.

---

## Part 2: The CHECK stage

### `00_check/check_for_updates.py`
- **What:** asks one source "do you have new data since last time?" *without downloading the data*.
- **In:** the source name (`wfp`, `fx`, `usda`, `faostat` or `worldbank`) and optionally `--save`. These come from `sys.argv`, the words typed after `python`.
- **Out:** an exit code (0 = new, 99 = unchanged, 1 = error), plus the files `data/state/last_seen.json` and `data/state/pending_<source>.txt`.
- **How each source reports its "version":**
  - **WFP:** HDX's CKAN API `package_show` gives each country file's `last_modified` date.
  - **FAOSTAT:** an HTTP **HEAD** request. HEAD asks the server for a file's details (`Last-Modified`, size) without downloading the 60 MB file.
  - **World Bank / FX:** the API's `lastupdated` field, asking for `per_page=1` because only the date matters.
  - **USDA:** the `publicationDate` of each pinned food, in groups of 20 (the API's limit).

  All the pieces are **sorted** and joined into one text. Sorting means the order of the answers never matters.
- **Check mode:** writes the version to `pending_<source>.txt`, then compares it with `last_seen.json`. Different (or a first run) → exit 0. Same → exit 99.
- **Save mode (`--save`):** copies the pending version into `last_seen.json` *without asking the website again*. That avoids a second API call (which once failed with USDA's "429 Too Many Requests"), and it saves exactly the version that was extracted.
- **Why exit codes:** they're the universal way programs answer yes or no to whoever started them. Airflow used 99 as "skip", and Dagster reads them in `check_then_extract`.
- **Tip:** delete `last_seen.json` to force a full refresh.

---

## Part 3: The EXTRACT stage (runs only for sources with new data)

All 5 scripts follow the same pattern: read `config/`, call a website, add `iso3`, and save a **raw** CSV with no cleaning. Cleaning is dbt's job.

### `01_extract/01_extract_wfp_prices.py`: food prices
- **Source:** WFP market prices, published on **HDX** (Humanitarian Data Exchange).
- **How:**
  1. For each country, `package_show` looks up its dataset by id (`wfp-food-prices-for-guatemala`). If that fails, `package_search` searches for it.
  2. Among the dataset's files ("resources"), it picks the main price CSV and skips the "quickcharts" summaries.
  3. It downloads the CSV with `skiprows=[1]`. HDX files have a second header row of **HXL tags** (`#date`, `#adm1+name`) that would turn numbers into text.
  4. It adds `iso3` and `country`, waits 1 second between countries (being polite to the server), and joins all countries with `pd.concat`.
- **Out:** `data/raw/wfp_prices_latam_raw.csv`, about 196,000 rows. Columns include `date, market, commodity, unit, pricetype (Retail/Wholesale), currency, price, usdprice`.

### `01_extract/02_extract_faostat_food_balance.py`: food supply per person
- **Source:** FAOSTAT Food Balance Sheets, as two **bulk ZIP** files: the new method (2010 on) and the historic one.
- **How:**
  - **Streaming download:** `requests.get(url, stream=True)` with `iter_content(1 MB)` writes the file piece by piece, so a big file never has to fit in memory.
  - **Cache:** ZIPs younger than 30 days are reused. When FAO publishes new files, Dagster deletes them first.
  - `zipfile` opens the ZIP and finds the file ending in `(Normalized).csv`. "Normalized" means long format: one row per country × item × element × year.
  - **Chunked reading:** `pd.read_csv(..., chunksize=200_000)` reads 200,000 rows at a time and keeps only rows whose `Area` is one of our FAOSTAT names. The full file covers every country in the world, millions of rows.
  - `encoding="latin-1"`, because FAO files are not UTF-8 (accents).
- **Out:** `faostat_fbs_latam_raw.csv` (about 500,000 rows) and `faostat_fbs_historic_latam_raw.csv` (about 1.18 million rows).

### `01_extract/03_extract_worldbank_malnutrition.py`: malnutrition, GDP, poverty
- **Source:** the World Bank API v2. No key needed.
- **How:**
  - One request per **indicator code** (for example `SH.STA.STNT.ZS` = stunting %, `NY.GDP.PCAP.CD` = GDP per capita in current US$), with all countries joined by `;` (`ARG;BOL;...;LCN`). `LCN` is the Latin America & Caribbean average, kept as a benchmark.
  - **Pagination:** the API answers in pages (`per_page=5000`). The loop keeps asking for `page + 1` until `page_info["pages"]`.
  - The answer is a list `[page_info, data_points]`. Empty years (`value = None`) are kept in the raw file.
- **Out:** `worldbank_malnutrition_latam_raw.csv`, long format: `iso3, country, indicator_code, indicator_name, year, value`.

### `01_extract/04_extract_usda_nutrients.py`: nutrients per 100 g
- **Source:** USDA FoodData Central. **Needs `USDA_API_KEY`.**
- **How:**
  - For each food in `usda_foods.csv`, it searches `foods/search` in the "Foundation" and "SR Legacy" databases (generic foods, not brands).
  - It chooses, in order: the **pinned `fdc_id`**, then the first match with kcal, then the first match. Pinning makes the result reproducible.
  - It prints the top matches so *you* can check them.
  - Output is **long format**: one row per food × nutrient.
  - **Safety:** on "429 Too Many Requests", or if any food is missing, it stops with `SystemExit` **without saving**, so a partial file never replaces a good one.
- **Out:** `usda_nutrients_raw.csv`, about 2,300 rows for 23 foods.

### `01_extract/05_extract_exchange_rates.py`: local currency per USD
- **Source:** the World Bank API, with indicators `PA.NUS.FCRF` (official exchange rate) and `PA.NUS.PPP` (purchasing power parity).
- **How:** the same pagination pattern as script 03. A `measure` column names each indicator.
- **Out:** `exchange_rates_latam_raw.csv`.
- **Why:** WFP usually gives `usdprice`, but not always. To convert, `usd = local price / lcu_per_usd` (LCU = local currency units).

---

## Part 4: The LOAD stage

### `02_load/01_upload_raw_to_gcs.py`: the data lake
- **What:** uploads the raw CSVs to the **GCS bucket** twice: a dated copy in `raw/history/<date>/` (kept forever) and `raw/latest/` (always the newest).
- **Google Cloud Storage (GCS):** file storage in the cloud. A **bucket** is a top folder with a worldwide unique name; the "folders" inside are just parts of the file names.
- **Data lake:** the place where raw files land exactly as downloaded and are never changed. With the dated copies you can rebuild any past day, even if the website changed its data.
- **How:**
  - `storage.Client.from_service_account_json(key_file)` logs in as the **service account** (the pipeline's robot user) with the key from `secrets/`.
  - `blob.upload_from_filename(...)` sends the file in 8 MB chunks; `bucket.copy_blob(...)` makes the `latest` copy **inside Google**, so a big file goes over your internet only once.
  - With source names (`wfp fx`) only those files are uploaded, plus any file still missing in `raw/latest/`. `state` backs up `data/state/last_seen.json`.

### `02_load/02_load_gcs_to_bigquery.py`: the warehouse load
- **What:** BigQuery loads each `raw/latest/*.csv` into the dataset **`raw`** (`raw.wfp_prices`, ...).
- **BigQuery:** Google's **serverless** data warehouse. There's no machine to manage: you send SQL, Google runs it on many servers and charges by data scanned (the first 1 TB a month is free). Like DuckDB it's **columnar**, so `SUM` and `GROUP BY` over millions of rows are fast.
- **Datasets** are BigQuery's schemas: `raw`, `config`, `staging`, `intermediate`, `marts`.
- **How:**
  - Reads only the **header line** of each file from GCS (`download_as_bytes(start=0, end=65535)`) to get the column names, and makes them BigQuery-friendly (`"Item Code"` → `item_code`), because BigQuery column names can't have spaces.
  - Builds a schema where every column is `STRING`: the same idea as `all_varchar` before. A strange value can never break the load; dbt decides the real types.
  - `load_table_from_uri("gs://...")` is a **load job**: BigQuery reads the file straight from the bucket, nothing passes through your PC, and load jobs are free.
  - `WRITE_TRUNCATE` replaces the table, so running it twice never creates duplicates.
  - It exits with an error if a file is missing, because dbt needs every table.
- **Why load "as is":** this is the "L" in ELT. The raw layer is a faithful copy of the source, so if a cleaning rule turns out wrong, you fix the SQL and rebuild. You never re-download.
- **The old way:** `_old_version/02_load_duckdb/01_load_raw_to_duckdb.py` loaded the CSVs into the DuckDB file on your PC.

---

## Part 5: The TRANSFORM stage (dbt)

### What dbt is, in one paragraph
dbt turns `SELECT` statements into tables. Each **model** is a `.sql` file with one `SELECT`. You write `{{ ref('other_model') }}` instead of a table name, and dbt works out the **dependency graph** (the DAG), runs models in the right order, creates the tables or views, and runs **tests**. The `{{ }}` parts are **Jinja**, a templating language: dbt fills them in before sending the SQL to BigQuery.

`dbt build` = `dbt seed` + `dbt run` + `dbt test`, in dependency order. If a test fails, the models after it are skipped.

### `03_transform_dbt/dbt_project.yml`: project settings
- `profile: smart_nutrition` tells dbt which connection to use (in `profiles.yml`).
- `seed-paths: ["../config"]` makes the config CSVs into **seeds**, small tables dbt loads itself. There's one copy, used by both Python and SQL.
- **`vars`** are settings used in SQL as `{{ var('daily_kcal') }}`: daily needs, the outlier factor (5×), egg weight (50 g), stale years (5), countries with untrusted exchange rates (CUB, VEN), and `wholesale_fallback`. You change the formula in one place.
- **Materializations** decide how each layer is stored:
  - `staging`: **view**, a saved query with no copy of the data, always fresh.
  - `intermediate` and `marts`: **table**, the result stored, so reads are fast for the dashboard.

### `03_transform_dbt/profiles.yml`: the connection
- `type: bigquery`, `method: service-account`: dbt logs in with the key file, like the load scripts.
- `project`, `keyfile` and `location` come from `env_var(...)`, so nothing secret is in the file. Dagster sets them from `.env`; by hand you set `$env:GCP_PROJECT_ID` first (see `GCP_SETUP.md`).
- `dataset: marts` is the default dataset; each layer sets its own with `+schema`.
- `threads: 4`: dbt runs up to 4 independent models at the same time.

### `03_transform_dbt/macros/generate_schema_name.sql`
- **Macro:** a reusable piece of Jinja, like a function for SQL.
- **Why:** by default dbt names a custom schema (a BigQuery dataset) `marts_staging`. This **overrides** dbt's built-in macro so the datasets are just `staging`, `intermediate` and `marts`.

### Seeds: `config/*.csv`, configured in `models/_seeds.yml`
- `dbt build` loads them first into dataset `config`.
- `_seeds.yml` sets column types (`pattern` must stay text) and tests (each `priority` is unique and not null).

### `models/staging/_sources.yml`
- Declares the **sources**: the `raw` tables made by the load step. Models read them with `{{ source('raw', 'wfp_prices') }}`.
- **Why declare them:** dbt (and Dagster) can then draw lineage all the way from raw data, and you get one place to describe each source.

### Staging layer (`models/staging/`): one model per raw table
Staging means **light cleaning only**: rename columns, cast text to real types, trim and lowercase, and keep the rows and columns we use. No business rules.

BigQuery types: `int64` (whole number), `float64` (decimal), `string`, `date`, `bool`.

| Model | Key techniques |
|---|---|
| `stg_exchange_rates` | `cast(year as int64)`, `cast(value as float64)`, drop rows with no value |
| `stg_wfp_prices` | `safe_cast(date as date)`: `safe_cast` returns NULL instead of crashing on a bad value. `lower(trim(...))` for text we filter on. `price_local` and `price_usd_wfp` as numbers. |
| `stg_faostat_food_balance` | **`union all`** stacks the historic (`year <= 2009`) and new (`>= 2010`) files. Both sides list the same columns by name, because the new file has an extra `note` column. Adds `method`. Keeps 4 "elements" and renames them with `CASE` (`'Food supply (kcal/capita/day)'` → `kcal_per_capita_day`). |
| `stg_worldbank_indicators` | `CASE` maps codes to short names (`SH.STA.STNT.ZS` → `stunting_pct`). Fixes `LCN` for the regional average. |
| `stg_usda_nutrients` | `CASE` with two conditions (name **and** unit), because Energy appears twice (KCAL and kJ) |

`_staging.yml` holds the tests, for example `not_null` on `iso3` and `accepted_values` on `method`.

### Intermediate layer (`models/intermediate/`): the business rules
Each model here is one logical step, so you can query and check every step on its own.

**`int_exchange_rates_yearly.sql`**
- **Pivot** from long to wide with **conditional aggregation**: `avg(if(measure = 'lcu_per_usd', value, null))`. `avg` skips NULLs, so only that measure counts. One row per country and year.
- `fx_usable` is false for CUB and VEN. The Jinja `{% for %}` loop writes `'CUB', 'VEN'` from the var.
- Test: `unique` on `concat(iso3, '-', cast(year as string))`, which checks that the combination is unique.

**`int_wfp_prices_usd.sql`**
- Keeps `retail` and `wholesale` prices and drops forecasts (`lower(priceflag) not like '%forecast%'`).
- `date_trunc(price_date, month)` turns 2024-03-15 into 2024-03-01, so prices can be grouped by month.
- **LEFT JOIN** with the usable exchange rates on `iso3 + year`. LEFT means "keep every price row even without a rate".
- **`CASE` waterfall** for the USD price, first match wins: WFP's own `usdprice` → the price itself if the currency is already USD → local price / World Bank rate. `usd_source` records which one was used.

**`int_wfp_prices_per_kg.sql`**: the most technical model. It uses **CTEs** (`with name as (...)`): named steps inside one query, read top to bottom.
1. `kg_per_word`: a small table written inline as a list of rows, `unnest(array<struct<word string, kg float64>>[('pound', 0.4536), ...])`. `unnest` turns a list into rows.
2. `unit_parts`: **regular expressions** split "46 KG" into the number 46 and the word "kg":
   - `regexp_extract(unit, r'^\s*([0-9]*\.?[0-9]+)')` captures the leading number (`r'...'` is a raw string, so `\s` stays as typed);
   - `regexp_replace` removes it, leaving the word.

   This is done once per *distinct* unit, not per row, because it's cheaper.
3. `unit_to_kg`: kg per unit. Eggs get extra rules (dozen = 12 × 50 g, tray = 30 eggs).
4. `matching_rules` and `commodity_to_food`: every commodity is tested against every mapping rule (`cross join` + `regexp_contains(...)`). Then **`qualify row_number() over (partition by commodity order by priority) = 1`** keeps the first matching rule, and a `left join` keeps commodities that match nothing.
   - A **window function** (`over (partition by ...)`) computes something per group *without* collapsing rows.
   - `qualify` filters on a window function's result, like a `WHERE` for window functions.
5. `converted`: `usd_per_kg = price_usd / kg_per_unit`. Rows whose unit can't be converted drop out here.
6. `retail_months` and `chosen_price_type`: for each country **and month**, retail is used when there's any retail food price, otherwise wholesale. This is why Guatemala after 2015 and Honduras, Colombia, Costa Rica and Paraguay have scores.
7. `with_median` and `is_outlier`: `percentile_cont(usd_per_kg, 0.5) over (partition by iso3, commodity, price_type)`; the 50th percentile is the median (BigQuery has no `median()`). A price more than 5× above or below that median is flagged as a typo.

### Marts layer (`models/marts/`): final tables for the dashboard
| Model | One row per | Technique / rule |
|---|---|---|
| `exchange_rates` | country, year | a copy of the intermediate model, for the dashboard |
| `wfp_prices_monthly` | country, commodity, month | `GROUP BY` with `avg` and the median of USD/kg (a `percentile_cont` window first, then `any_value` in the `GROUP BY`), `count(distinct market)`, outliers removed, `price_type` kept |
| `wfp_unmapped_commodities` | commodity | foods with no USDA match. Your to-do list for `commodity_mapping.csv`. |
| `wfp_unknown_units` | unit, commodity | units that can't be converted to kg |
| `faostat_food_supply` | country, item, year | pivot of the 4 measures with `sum(if(measure = ..., value, null))` |
| `faostat_country_totals` | country, year | the "Grand Total" item, meaning the whole diet |
| `worldbank_country_year` | country, year | pivot, one column per indicator |
| `worldbank_latest` | country, indicator | `row_number() over (partition by iso3, indicator order by year desc) = 1` keeps the latest year. `data_age_years = extract(year from current_date()) - year`, and `is_stale` is older than 5 years. Surveys happen in different years per country, so always show the year. |
| `usda_nutrients_per_100g` | food | pivot from long to wide with `max(if(...))` |
| `smart_score_monthly` | country, food, month | **the core formula** (below) |
| `smart_score_latest` | country, food | average of each country's **own** last 12 months (`max(month) over (partition by iso3)`), retail preferred, then `rank()` |
| `country_overview` | country | joins stunting, GDP, kcal supply and the best food. `has_price_data` and `price_type` are dashboard flags. |
| `guatemala_story` | Guatemala food | the featured story, ranked |

**The smart score (`smart_score_monthly.sql`):**
1. `nutrient per kg = nutrient per 100 g × 10`
2. `nutrient per USD = nutrient per kg / USD per kg`, using the **median** price, which is less affected by one odd market.
3. `share of daily need per USD = nutrient per USD / daily need` (2000 kcal, 50 g protein, 18 mg iron).
4. `smart_score` = the average of the kcal, protein and iron shares that are not missing (sum with `coalesce(x, 0)`, divided by how many are present). A score of 2.0 means 1 US dollar buys about 2 days of those needs.
5. `usd_per_1000_kcal = 1000 / kcal_per_usd`: the cost of 1,000 calories, easy to explain on a chart.

`rank() over (partition by iso3, month order by smart_score desc)` ranks the foods inside each country and month.

### Tests
- **Generic tests** are declared in `_staging.yml`, `_intermediate.yml`, `_marts.yml` and `_seeds.yml`: `not_null`, `unique`, `accepted_values`. dbt writes the SQL for you.
- **Singular test:** `tests/assert_smart_score_is_positive.sql` is a query that must return **zero rows**. Any row it returns is a failure.
- **Why tests:** they run on every build. Bad data stops at the test instead of reaching your dashboard.

### What dbt creates on disk
- `target/`: compiled SQL (handy to see the final SQL after Jinja) and `manifest.json`, which Dagster reads.
- `logs/dbt.log`: the full log.

Both are rebuilt every run and ignored by Git.

---

## Part 6: FINISH (back in `definitions.py`)
1. `save_update_state` runs `check_for_updates.py <source> --save` for each source that was `new`, which moves `pending_<source>.txt` into `last_seen.json`. Tomorrow's check then says "unchanged" until the source publishes again. Then it backs up `last_seen.json` to the bucket (`state/`).
2. `sources_ok` turns the run red if a source failed today. That source wasn't saved, so it's retried tomorrow automatically.

---

## Part 7: Where the results live and how to look at them
- **BigQuery** (https://console.cloud.google.com/bigquery): everything is here, in datasets `raw`, `config`, `staging`, `intermediate` and `marts`. The dashboard should read **`marts`** only. Type SQL in the console, e.g. `SELECT * FROM marts.country_overview`.
- **GCS bucket** (https://console.cloud.google.com/storage/browser): `raw/history/<date>/`, `raw/latest/` and `state/`.
- Python:
  ```python
  from google.cloud import bigquery
  client = bigquery.Client.from_service_account_json("secrets/gcp-key.json")
  client.query("SELECT * FROM marts.country_overview").to_dataframe()
  ```
- **Looker Studio** (free) and **Power BI** connect to BigQuery directly, which makes the dashboard step easy.
- **Dagster** (http://localhost:3000): Assets > Lineage shows the whole graph. Click a run to see each step's log.
- **dbt docs**: from `03_transform_dbt`, run `dbt docs generate` and then `dbt docs serve`. It's a website with every model, column and test.

## Part 8: Other folders
- `data/raw/`: CSVs from the extract stage. Never edit them by hand. `_downloads/` holds the FAOSTAT ZIP cache.
- `data/state/`: `last_seen.json` and `pending_*.txt`, from the check stage.
- `data/processed/`: no longer used. It was the output of the old pandas transforms.
- `.dagster_home/`: Dagster's run history, logs and stored step outputs.
- `_old_version/`: an archive, kept for learning and comparison.
  - The first Guatemala-only extract scripts.
  - `02_transform_pandas/` and `03_load_pandas/`: the old ETL version. The dbt version gives **identical** results, checked row by row.
  - `airflow/`: the Docker-based Airflow version, replaced by Dagster because Docker isn't running on your PC.
  - `02_load_duckdb/`: the DuckDB load script, replaced by GCS + BigQuery. `data/warehouse/smart_nutrition.duckdb` is the last DuckDB copy; it's no longer updated.

## How the decisions fit together
| Decision | Reason |
|---|---|
| GCS data lake + BigQuery warehouse | Raw files kept with their date in cheap storage; a serverless warehouse that dashboards connect to; the standard GCP data stack |
| ELT, with raw loaded as text | One faithful copy of each source; all rules in tested SQL; rebuild without re-downloading |
| dbt layers: staging → intermediate → marts | Each layer has one job, so a bug is easy to find. Marts are the only thing the dashboard reads. |
| Config CSVs as seeds | Change countries, foods and mappings without code; one copy for Python and SQL |
| Check before extract | Daily runs take seconds when nothing changed, and sources aren't hammered |
| Save state only after dbt succeeds | A failed day is retried automatically |
| Status words instead of crashing | One broken website doesn't block the other four |
| Everything in USD; join on `iso3` | Countries become comparable; names differ between sources but codes don't |
| Retail first, wholesale as a fallback, flagged with `price_type` | More countries and newer data, while being honest that wholesale is cheaper |
