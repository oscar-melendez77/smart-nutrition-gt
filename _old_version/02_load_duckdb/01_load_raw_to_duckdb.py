"""
01_load_raw_to_duckdb.py
------------------------
WHAT THIS SCRIPT DOES  (the "L" in ELT)
    Copies every raw CSV from data/raw/ into the DuckDB database, AS IS,
    in a schema (a folder inside the database) called "raw":

        data/raw/wfp_prices_latam_raw.csv   ->  raw.wfp_prices
        data/raw/exchange_rates_latam_raw.csv -> raw.exchange_rates
        ...

    No cleaning happens here. Every column is loaded as TEXT
    (all_varchar=true), so a strange value can never make the load fail.
    dbt (folder 03_transform_dbt/) then reads these raw tables and does
    ALL the cleaning, type casting and joining with SQL.

    Tables are REPLACED on every run, so running it twice never creates
    duplicates.

    Database file: data/warehouse/smart_nutrition.duckdb

HOW TO RUN (from the project folder)
    python 02_load/01_load_raw_to_duckdb.py
"""

import os
import duckdb

print("=" * 60)
print("LOAD: data/raw/*.csv -> DuckDB schema 'raw'")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Folders and files
# ---------------------------------------------------------------------------
script_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(script_folder)
raw_folder = os.path.join(project_folder, "data", "raw")
warehouse_folder = os.path.join(project_folder, "data", "warehouse")
os.makedirs(warehouse_folder, exist_ok=True)
database_file = os.path.join(warehouse_folder, "smart_nutrition.duckdb")

# raw CSV file name  ->  table name inside the "raw" schema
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
# STEP 2: Open (or create) the database and the "raw" schema
# ---------------------------------------------------------------------------
print("Database:", database_file)
connection = duckdb.connect(database_file)
connection.execute("CREATE SCHEMA IF NOT EXISTS raw")

# ---------------------------------------------------------------------------
# STEP 3: Load each CSV into its raw table
# ---------------------------------------------------------------------------
missing = []
for file_name, table_name in files_to_load.items():
    csv_path = os.path.join(raw_folder, file_name)
    if not os.path.exists(csv_path):
        print("   MISSING", file_name, "(run its extract script first)")
        missing.append(file_name)
        continue

    # Forward slashes work on Windows too.
    # quote/escape are set by hand: DuckDB guesses them from the first rows,
    # and FAOSTAT only has quoted text ("Fats, Animals, Raw") further down.
    csv_path_sql = csv_path.replace("\\", "/")
    connection.execute(
        "CREATE OR REPLACE TABLE raw." + table_name + " AS "
        "SELECT * FROM read_csv('" + csv_path_sql + "', header=true, all_varchar=true, quote='\"', escape='\"')"
    )
    row_count = connection.execute("SELECT COUNT(*) FROM raw." + table_name).fetchone()[0]
    print("   loaded raw." + table_name, "->", row_count, "rows")

connection.close()

# ---------------------------------------------------------------------------
# STEP 4: Fail loudly if something is missing, because dbt needs every table
# ---------------------------------------------------------------------------
if len(missing) > 0:
    raise SystemExit("ERROR: missing raw files: " + ", ".join(missing))

print("\nDone. Next step: cd 03_transform_dbt  and run  dbt build")
