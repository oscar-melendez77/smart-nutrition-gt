"""
01_extract_wfp_prices.py
------------------------
WHAT THIS SCRIPT DOES
    Downloads World Food Programme (WFP) food prices for every Latin American
    country listed in config/latam_countries.csv, from HDX (the Humanitarian
    Data Exchange), and saves them all in ONE file:
        data/raw/wfp_prices_latam_raw.csv

    WFP does not track every country (for example it may not cover Chile or
    Uruguay). The script tells you which countries were found and which not.

    Good news for "everything in USD": WFP files already include a
    "usdprice" column next to the local-currency "price" column.

    No API key needed.

HOW TO RUN (from the project folder)
    python 01_extract/01_extract_wfp_prices.py
"""

# ---------------------------------------------------------------------------
# STEP 0: Imports
# ---------------------------------------------------------------------------
import os            # folder paths
import io            # read downloaded text as if it were a file
import time          # small pauses between downloads
import requests      # download data from the web
import pandas as pd  # tables (DataFrames)

print("=" * 60)
print("EXTRACT 1: WFP food prices for Latin America (source: HDX)")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Folders
# ---------------------------------------------------------------------------
# This script lives in <project>/01_extract/, so the project folder is
# one level up.
script_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(script_folder)
raw_folder = os.path.join(project_folder, "data", "raw")
os.makedirs(raw_folder, exist_ok=True)

output_file = os.path.join(raw_folder, "wfp_prices_latam_raw.csv")

# ---------------------------------------------------------------------------
# STEP 2: Read the list of countries we care about
# ---------------------------------------------------------------------------
# Edit config/latam_countries.csv to add or remove countries.
countries = pd.read_csv(os.path.join(project_folder, "config", "latam_countries.csv"))
print("Countries in config:", len(countries))

# ---------------------------------------------------------------------------
# STEP 3: For each country, find its WFP dataset on HDX and download it
# ---------------------------------------------------------------------------
# HDX runs on CKAN, which has a free JSON API:
#   package_show   -> describe ONE dataset by its id
#                     (e.g. "wfp-food-prices-for-guatemala")
#   package_search -> search datasets (used if the id above doesn't exist)
# The dataset id of each country is in config/latam_countries.csv
# (column hdx_wfp_dataset).
#
# Inside a dataset there are several files ("resources"). On HDX the main
# file is shown as "<Country> - Food Prices" and its link ends with
# wfp_food_prices_<iso3>.csv. There is also a small "QuickCharts" file we
# must NOT take.
show_url = "https://data.humdata.org/api/3/action/package_show"
search_url = "https://data.humdata.org/api/3/action/package_search"

# Some websites reject requests that don't say who they are, so we send
# a simple "User-Agent".
headers = {"User-Agent": "smart-nutrition-latam-student-project"}

all_countries_prices = []   # one table per country goes in this list
found = []
not_found = []

for index, row in countries.iterrows():
    iso3 = row["iso3"]
    country = row["country"]
    dataset_id = row["hdx_wfp_dataset"]
    print("\n---", country, "(" + iso3 + ") ---")

    # 3a. Try to get the dataset directly by its id
    response = requests.get(show_url, params={"id": dataset_id}, headers=headers, timeout=60)
    print("   [debug] package_show", dataset_id, "-> HTTP", response.status_code)

    dataset = None
    if response.status_code == 200:
        dataset = response.json()["result"]
    else:
        # 3b. The id didn't work: search for "<country> food prices" from WFP
        params = {"q": country + " food prices", "fq": "organization:wfp", "rows": 10}
        response = requests.get(search_url, params=params, headers=headers, timeout=60)
        print("   [debug] package_search ->", response.url, "-> HTTP", response.status_code)
        if response.status_code == 200:
            for result in response.json()["result"]["results"]:
                print("   [debug]    candidate dataset:", result["name"], "|", result["title"])
                if result["name"].startswith("wfp-food-prices-for") and dataset is None:
                    if country.lower() in result["title"].lower():
                        dataset = result

    if dataset is None:
        print("   No WFP dataset for this country on HDX. Skipping.")
        not_found.append(country)
        continue

    print("   Dataset:", dataset["name"], "|", dataset["title"])

    # 3c. Pick the main CSV file among the dataset's files
    csv_url = None
    for resource in dataset["resources"]:
        name = resource.get("name", "")
        url = resource.get("url", "")
        file_format = resource.get("format", "").upper()
        print("   [debug]    file:", repr(name), "| format:", file_format, "| url:", url)

        is_csv = file_format == "CSV" or url.lower().endswith(".csv")
        is_quickcharts = "quickcharts" in name.lower() or "qc_" in url.lower()
        looks_like_prices = ("wfp_food_prices_" + iso3.lower()) in url.lower() or name.lower().endswith("food prices")

        if is_csv and not is_quickcharts and looks_like_prices and csv_url is None:
            csv_url = url

    if csv_url is None:
        print("   Dataset found but no price CSV inside it. Skipping.")
        not_found.append(country)
        continue

    # 3d. Download it
    print("   Downloading", csv_url)
    csv_response = requests.get(csv_url, headers=headers, timeout=120)
    print("   [debug] download -> HTTP", csv_response.status_code)
    csv_response.raise_for_status()

    # HDX files have an extra 2nd row with "HXL tags" (#date, #adm1+name...).
    # skiprows=[1] skips it so numbers stay numbers.
    prices = pd.read_csv(io.StringIO(csv_response.text), skiprows=[1])

    # 3e. Add the country columns (the WFP file itself doesn't have them)
    prices.insert(0, "iso3", iso3)
    prices.insert(1, "country", country)

    print("   Rows:", len(prices), "| dates:", prices["date"].min(), "to", prices["date"].max(),
          "| commodities:", prices["commodity"].nunique())

    all_countries_prices.append(prices)
    found.append(country)
    time.sleep(1)   # be polite to the server

# ---------------------------------------------------------------------------
# STEP 4: Put all countries together in one table
# ---------------------------------------------------------------------------
if len(all_countries_prices) == 0:
    raise SystemExit("ERROR: no country data was downloaded.")

latam_prices = pd.concat(all_countries_prices, ignore_index=True)

print("\n" + "=" * 60)
print("Countries WITH WFP data    (" + str(len(found)) + "):", found)
print("Countries WITHOUT WFP data (" + str(len(not_found)) + "):", not_found)
print("Total rows:", len(latam_prices))
print("Columns:", list(latam_prices.columns))

print("\nRows per country:")
print(latam_prices["country"].value_counts())

# Check how many rows have a USD price (we need USD for the whole project)
if "usdprice" in latam_prices.columns:
    rows_with_usd = latam_prices["usdprice"].notna().sum()
    print("\nRows with a USD price:", rows_with_usd, "of", len(latam_prices))

# ---------------------------------------------------------------------------
# STEP 5: Save the RAW data (no cleaning here; that's the transform stage)
# ---------------------------------------------------------------------------
latam_prices.to_csv(output_file, index=False, encoding="utf-8")
print("\nSaved to:", output_file)
print("Done.")
