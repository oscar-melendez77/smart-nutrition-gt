"""
04_transform_worldbank.py
-------------------------
WHAT THIS SCRIPT DOES
    Tidies the World Bank malnutrition indicators.

    Surveys happen in different years in each country (Guatemala 2021,
    Venezuela 2009...), so comparing "2023" for everyone doesn't work.
    We build two tables:

    1) worldbank_country_year.csv
         one row per country + year, one column per indicator
         (stunting_pct, wasting_pct, ... gdp_per_capita_usd ...)
    2) worldbank_latest.csv
         one row per country + indicator with the LATEST available value,
         its year, how old it is (data_age_years), and is_stale = True when
         it is more than 5 years old. Use this for "compare countries" charts.

    LCN (Latin America & Caribbean average) is kept as a benchmark row.

HOW TO RUN (from the project folder)
    python 02_transform/04_transform_worldbank.py
"""

import os
import datetime
import pandas as pd

print("=" * 60)
print("TRANSFORM 4: World Bank malnutrition indicators")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Folders and files
# ---------------------------------------------------------------------------
script_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(script_folder)
raw_file = os.path.join(project_folder, "data", "raw", "worldbank_malnutrition_latam_raw.csv")
processed_folder = os.path.join(project_folder, "data", "processed")
os.makedirs(processed_folder, exist_ok=True)
wide_output = os.path.join(processed_folder, "worldbank_country_year.csv")
latest_output = os.path.join(processed_folder, "worldbank_latest.csv")

if not os.path.exists(raw_file):
    raise SystemExit("ERROR: run 01_extract/03_extract_worldbank_malnutrition.py first. Missing: " + raw_file)

# Short, readable column names for each indicator code
short_names = {
    "SH.STA.STNT.ZS": "stunting_pct",
    "SH.STA.WAST.ZS": "wasting_pct",
    "SH.STA.MALN.ZS": "underweight_pct",
    "SH.STA.OWGH.ZS": "overweight_pct",
    "SN.ITK.DEFC.ZS": "undernourishment_pct",
    "SH.ANM.CHLD.ZS": "child_anemia_pct",
    "NY.GDP.PCAP.CD": "gdp_per_capita_usd",
    "SI.POV.DDAY": "extreme_poverty_pct",
    "SP.POP.TOTL": "population",
}
stale_after_years = 5
this_year = datetime.date.today().year

# ---------------------------------------------------------------------------
# STEP 2: Read and clean
# ---------------------------------------------------------------------------
wb = pd.read_csv(raw_file)
print("Raw rows:", len(wb))
wb = wb[wb["value"].notna()].copy()
wb["year"] = wb["year"].astype(int)
wb["indicator"] = wb["indicator_code"].map(short_names)
wb = wb[wb["indicator"].notna()]
print("Rows with a value:", len(wb))

# The World Bank calls the region "Latin America & Caribbean" with code LCN
# (the API sometimes returns an empty iso3 for regions, so we fix it)
wb.loc[wb["country"] == "Latin America & Caribbean", "iso3"] = "LCN"

# ---------------------------------------------------------------------------
# STEP 3: Wide table: one row per country + year
# ---------------------------------------------------------------------------
wide = wb.pivot_table(index=["iso3", "country", "year"], columns="indicator", values="value", aggfunc="mean").reset_index()
wide.columns.name = None
wide = wide.sort_values(["iso3", "year"])
print("\nCountry-year rows:", len(wide))

# ---------------------------------------------------------------------------
# STEP 4: Latest value per country + indicator, with its age
# ---------------------------------------------------------------------------
latest = wb.sort_values("year").groupby(["iso3", "indicator"]).tail(1)
latest = latest[["iso3", "country", "indicator", "indicator_name", "year", "value"]].rename(columns={"year": "latest_year"})
latest["data_age_years"] = this_year - latest["latest_year"]
latest["is_stale"] = latest["data_age_years"] > stale_after_years
latest = latest.sort_values(["indicator", "iso3"])

print("\nLatest stunting per country (stale = older than", stale_after_years, "years):")
stunting = latest[latest["indicator"] == "stunting_pct"].sort_values("value", ascending=False)
print(stunting[["country", "latest_year", "value", "data_age_years", "is_stale"]].to_string(index=False))

# ---------------------------------------------------------------------------
# STEP 5: Save
# ---------------------------------------------------------------------------
wide.to_csv(wide_output, index=False, encoding="utf-8")
latest.to_csv(latest_output, index=False, encoding="utf-8")
print("\nSaved:", wide_output)
print("Saved:", latest_output)
print("Done.")
