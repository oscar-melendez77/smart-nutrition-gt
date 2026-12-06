"""
01_extract_wfp_prices.py
------------------------
WHAT THIS SCRIPT DOES
    Downloads the World Food Programme (WFP) food price data for Guatemala
    from HDX (the Humanitarian Data Exchange) and saves it as a CSV file in
    data/raw/wfp_prices_gtm_raw.csv

    No API key needed.

HOW TO RUN (from the project folder)
    python 01_extract_wfp_prices.py

WHAT YOU GET
    One row per (date, market, commodity, unit) with the price in GTQ
    (quetzales) and USD. Example commodities: maize, black beans, rice, eggs.
"""

# ---------------------------------------------------------------------------
# STEP 0: Imports (the libraries we use)
# ---------------------------------------------------------------------------
import os          # to build folder paths and create folders
import io          # to read downloaded text as if it were a file
import requests    # to make web requests (download data)
import pandas as pd  # to work with tables (DataFrames)

print("=" * 60)
print("STEP 1: Extract WFP food prices for Guatemala (source: HDX)")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Decide where the output file goes
# ---------------------------------------------------------------------------
# __file__ is the path of THIS script. We save next to it, in data/raw,
# so it works no matter which folder you run it from.
project_folder = os.path.dirname(os.path.abspath(__file__))
raw_folder = os.path.join(project_folder, "data", "raw")
os.makedirs(raw_folder, exist_ok=True)   # creates the folder if missing

output_file = os.path.join(raw_folder, "wfp_prices_gtm_raw.csv")

# ---------------------------------------------------------------------------
# STEP 2: Ask HDX which files belong to the "WFP food prices for Guatemala"
#         dataset.
# ---------------------------------------------------------------------------
# HDX runs on a system called CKAN. Its "package_show" API returns a JSON
# description of a dataset, including the download link of every file.
# We look the link up instead of hard-coding it, because HDX changes the
# link every time WFP uploads new data.
dataset_id = "wfp-food-prices-for-guatemala"
api_url = "https://data.humdata.org/api/3/action/package_show"

print("Asking HDX for the list of files in dataset:", dataset_id)
response = requests.get(api_url, params={"id": dataset_id}, timeout=60)
response.raise_for_status()   # stops the script with an error if it failed

dataset_info = response.json()["result"]
print("Dataset title:", dataset_info["title"])
print("Number of files in the dataset:", len(dataset_info["resources"]))

# ---------------------------------------------------------------------------
# STEP 3: Find the main CSV file (it is called wfp_food_prices_gtm.csv)
# ---------------------------------------------------------------------------
csv_url = None
for resource in dataset_info["resources"]:
    file_name = resource["name"].lower()
    print("   found file:", resource["name"])
    if file_name.endswith(".csv") and "wfp_food_prices_gtm" in file_name:
        csv_url = resource["url"]

if csv_url is None:
    # If HDX ever renames the file, take the first CSV we find instead.
    for resource in dataset_info["resources"]:
        if resource.get("format", "").upper() == "CSV" and csv_url is None:
            csv_url = resource["url"]

if csv_url is None:
    raise SystemExit("ERROR: could not find a CSV file in the HDX dataset.")

print("Downloading:", csv_url)

# ---------------------------------------------------------------------------
# STEP 4: Download the CSV and load it into a pandas table
# ---------------------------------------------------------------------------
csv_response = requests.get(csv_url, timeout=120)
csv_response.raise_for_status()

# HDX files have an extra 2nd row with "HXL tags" (like #date, #adm1+name).
# skiprows=[1] skips that row so every column keeps its real data type.
prices = pd.read_csv(io.StringIO(csv_response.text), skiprows=[1])

print("Rows downloaded:", len(prices))
print("Columns:", list(prices.columns))

# ---------------------------------------------------------------------------
# STEP 5: Quick look at what we got (helps you check it makes sense)
# ---------------------------------------------------------------------------
print("\nFirst 5 rows:")
print(prices.head())

if "date" in prices.columns:
    print("\nDate range:", prices["date"].min(), "to", prices["date"].max())
if "commodity" in prices.columns:
    print("\nNumber of different commodities:", prices["commodity"].nunique())
    print("Top 15 commodities by number of price records:")
    print(prices["commodity"].value_counts().head(15))

# ---------------------------------------------------------------------------
# STEP 6: Save the RAW data (we don't clean anything here on purpose;
#         cleaning will be a separate "transform" step later)
# ---------------------------------------------------------------------------
prices.to_csv(output_file, index=False, encoding="utf-8")
print("\nSaved", len(prices), "rows to:", output_file)
print("Done.")
