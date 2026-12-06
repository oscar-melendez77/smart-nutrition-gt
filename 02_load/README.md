# 02_load (the "L" in ELT)

Two steps, both on Google Cloud (setup: `../GCP_SETUP.md`):

**1. `01_upload_raw_to_gcs.py`: data lake.** Uploads the CSVs in `data/raw/` to your GCS bucket:

```
gs://<bucket>/raw/history/2026-12-05/wfp_prices_latam_raw.csv   <- dated copy, kept forever
gs://<bucket>/raw/latest/wfp_prices_latam_raw.csv               <- always the newest copy
gs://<bucket>/state/last_seen.json                              <- backup of data/state (argument "state")
```

`python 02_load/01_upload_raw_to_gcs.py` uploads everything; `... wfp fx` uploads only those sources (plus any file still missing in `raw/latest/`).

**2. `02_load_gcs_to_bigquery.py`: warehouse.** BigQuery loads each `raw/latest/` file into the dataset `raw`:

| File in the bucket | BigQuery table |
|---|---|
| `wfp_prices_latam_raw.csv` | `raw.wfp_prices` |
| `exchange_rates_latam_raw.csv` | `raw.exchange_rates` |
| `faostat_fbs_latam_raw.csv` | `raw.faostat_fbs` |
| `faostat_fbs_historic_latam_raw.csv` | `raw.faostat_fbs_historic` |
| `worldbank_malnutrition_latam_raw.csv` | `raw.worldbank_malnutrition` |
| `usda_nutrients_raw.csv` | `raw.usda_nutrients` |

Every column is loaded as text (`STRING`) and nothing is cleaned. That's on purpose: in ELT the raw data lands untouched, and dbt (`03_transform_dbt/`) does the cleaning and type casting in SQL. Column names become lowercase with `_` instead of spaces (`Item Code` -> `item_code`), because BigQuery doesn't allow spaces. Tables are replaced on every run, and load jobs are free.

Both scripts read `GCP_PROJECT_ID`, `GCS_BUCKET`, `GCP_LOCATION` and `GCP_KEYFILE` from `.env`.

The old DuckDB load script is in `_old_version/02_load_duckdb/`.
