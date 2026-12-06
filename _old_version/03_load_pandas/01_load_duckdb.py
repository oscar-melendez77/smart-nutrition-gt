"""
01_load_duckdb.py
-----------------
WHAT THIS SCRIPT DOES
    Loads every clean CSV from data/processed/ into ONE DuckDB database file:
        data/warehouse/smart_nutrition.duckdb

    DuckDB is a small "analytics database in a file" (like SQLite, but made
    for analysis). Power BI, Tableau, Python, or the DuckDB command line can
    all read it, and you can query it with SQL.

    Each CSV becomes a table with the same name (wfp_prices_monthly.csv ->
    table wfp_prices_monthly). Tables are REPLACED on every run, so the
    pipeline can run every month without creating duplicates.

    It also creates two "views" (saved SQL queries) for the dashboard:
      v_country_overview  -> 1 row per country: stunting, GDP, kcal supply,
                             best value food and its smart score
      v_guatemala_story   -> Guatemala's smart score ranking

HOW TO RUN (from the project folder)
    python 03_load/01_load_duckdb.py
"""

import os
import duckdb

print("=" * 60)
print("LOAD: data/processed/*.csv -> DuckDB")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Folders and files
# ---------------------------------------------------------------------------
script_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(script_folder)
processed_folder = os.path.join(project_folder, "data", "processed")
warehouse_folder = os.path.join(project_folder, "data", "warehouse")
os.makedirs(warehouse_folder, exist_ok=True)
database_file = os.path.join(warehouse_folder, "smart_nutrition.duckdb")

# The tables we expect (file name without .csv). Missing ones are skipped.
tables = [
    "exchange_rates",
    "wfp_prices_monthly",
    "wfp_unmapped_commodities",
    "faostat_food_supply",
    "faostat_country_totals",
    "worldbank_country_year",
    "worldbank_latest",
    "usda_nutrients_per_100g",
    "smart_score_monthly",
    "smart_score_latest",
]

# ---------------------------------------------------------------------------
# STEP 2: Open (or create) the database file
# ---------------------------------------------------------------------------
print("Database:", database_file)
connection = duckdb.connect(database_file)

# ---------------------------------------------------------------------------
# STEP 3: Load each CSV as a table
# ---------------------------------------------------------------------------
loaded = []
for table_name in tables:
    csv_path = os.path.join(processed_folder, table_name + ".csv")
    if not os.path.exists(csv_path):
        print("   SKIP", table_name, "(file not found)")
        continue

    # read_csv_auto guesses column types. Forward slashes work on Windows too.
    csv_path_sql = csv_path.replace("\\", "/")
    connection.execute(
        "CREATE OR REPLACE TABLE " + table_name + " AS SELECT * FROM read_csv_auto('" + csv_path_sql + "', header=true)"
    )
    row_count = connection.execute("SELECT COUNT(*) FROM " + table_name).fetchone()[0]
    print("   loaded", table_name, "->", row_count, "rows")
    loaded.append(table_name)

# ---------------------------------------------------------------------------
# STEP 4: Views for the dashboard (only if their tables exist)
# ---------------------------------------------------------------------------
if "worldbank_latest" in loaded and "smart_score_latest" in loaded and "faostat_country_totals" in loaded:
    connection.execute("""
        CREATE OR REPLACE VIEW v_country_overview AS
        WITH stunting AS (
            SELECT iso3, country, value AS stunting_pct, latest_year AS stunting_year, is_stale AS stunting_is_stale
            FROM worldbank_latest WHERE indicator = 'stunting_pct'
        ),
        gdp AS (
            SELECT iso3, value AS gdp_per_capita_usd, latest_year AS gdp_year
            FROM worldbank_latest WHERE indicator = 'gdp_per_capita_usd'
        ),
        kcal AS (
            SELECT iso3, year AS kcal_year, kcal_per_capita_day, protein_g_per_capita_day
            FROM faostat_country_totals
            QUALIFY ROW_NUMBER() OVER (PARTITION BY iso3 ORDER BY year DESC) = 1
        ),
        best_food AS (
            SELECT iso3, commodity AS best_value_food, smart_score AS best_smart_score,
                   usd_per_1000_kcal AS best_usd_per_1000_kcal, last_month AS price_last_month
            FROM smart_score_latest WHERE rank_in_country = 1
            QUALIFY ROW_NUMBER() OVER (PARTITION BY iso3 ORDER BY smart_score DESC) = 1
        )
        SELECT s.iso3, s.country, s.stunting_pct, s.stunting_year, s.stunting_is_stale,
               g.gdp_per_capita_usd, g.gdp_year,
               k.kcal_per_capita_day, k.protein_g_per_capita_day, k.kcal_year,
               b.best_value_food, b.best_smart_score, b.best_usd_per_1000_kcal, b.price_last_month,
               (b.iso3 IS NOT NULL) AS has_price_data
        FROM stunting s
        LEFT JOIN gdp g USING (iso3)
        LEFT JOIN kcal k USING (iso3)
        LEFT JOIN best_food b USING (iso3)
        ORDER BY s.stunting_pct DESC
    """)
    print("   created view v_country_overview")

if "smart_score_latest" in loaded:
    connection.execute("""
        CREATE OR REPLACE VIEW v_guatemala_story AS
        SELECT * FROM smart_score_latest WHERE iso3 = 'GTM' ORDER BY rank_in_country
    """)
    print("   created view v_guatemala_story")

# ---------------------------------------------------------------------------
# STEP 5: Quick check
# ---------------------------------------------------------------------------
if "v_country_overview" in [row[0] for row in connection.execute("SELECT table_name FROM information_schema.tables").fetchall()]:
    print("\nCountry overview (first 10 rows):")
    print(connection.execute("SELECT country, stunting_pct, gdp_per_capita_usd, best_value_food, ROUND(best_smart_score, 2) AS score FROM v_country_overview LIMIT 10").df().to_string(index=False))

connection.close()
print("\nLoaded", len(loaded), "tables into", database_file)
print("Done.")
