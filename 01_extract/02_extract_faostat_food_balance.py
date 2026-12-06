"""
02_extract_faostat_food_balance.py
----------------------------------
WHAT THIS SCRIPT DOES
    Downloads FAOSTAT "Food Balance Sheets" (how much of each food a country
    produces, imports, exports and has available per person per day, in kcal,
    protein and fat) and keeps only the Latin American countries listed in
    config/latam_countries.csv.

    FAOSTAT's new API asks you to register for a token, so instead we use the
    free BULK download files (big ZIP files with every country in the world),
    then keep our countries ourselves.

    Two files are downloaded:
      - FoodBalanceSheets          -> new method, 2010 to latest year
      - FoodBalanceSheetsHistoric  -> old method, 1961 to 2013
    (FAO changed the method in 2010, so the two are saved separately.)

    These are quantities (kcal, grams, tonnes), not money, so no currency
    conversion is needed here.

    No API key needed. The ZIPs are large (tens of MB each), so the first run
    can take a few minutes. They are kept in data/raw/_downloads, and runs in
    the next 30 days reuse them instead of downloading again.

HOW TO RUN (from the project folder)
    python 01_extract/02_extract_faostat_food_balance.py

OUTPUT
    data/raw/faostat_fbs_latam_raw.csv
    data/raw/faostat_fbs_historic_latam_raw.csv
"""

import os
import time
import zipfile
import requests
import pandas as pd

print("=" * 60)
print("EXTRACT 2: FAOSTAT Food Balance Sheets for Latin America")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Folders
# ---------------------------------------------------------------------------
script_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(script_folder)
raw_folder = os.path.join(project_folder, "data", "raw")
download_folder = os.path.join(raw_folder, "_downloads")   # big ZIPs go here
os.makedirs(download_folder, exist_ok=True)

# ---------------------------------------------------------------------------
# STEP 2: Our countries. FAOSTAT uses its own names (e.g. "Bolivia
# (Plurinational State of)"), stored in the faostat_name column.
# ---------------------------------------------------------------------------
countries = pd.read_csv(os.path.join(project_folder, "config", "latam_countries.csv"))
faostat_names = list(countries["faostat_name"])
print("Countries to keep:", len(faostat_names))

# A small "translator" from FAOSTAT name -> ISO3 code, so every output row
# gets the same iso3 code the other sources use.
faostat_name_to_iso3 = dict(zip(countries["faostat_name"], countries["iso3"]))

# ---------------------------------------------------------------------------
# STEP 3: The files we want: (zip name on FAO's server, our output csv)
# ---------------------------------------------------------------------------
base_url = "https://bulks-faostat.fao.org/production/"

files_to_get = [
    ("FoodBalanceSheets_E_All_Data_(Normalized).zip", "faostat_fbs_latam_raw.csv"),
    ("FoodBalanceSheetsHistoric_E_All_Data_(Normalized).zip", "faostat_fbs_historic_latam_raw.csv"),
]

# ---------------------------------------------------------------------------
# STEP 4: For each file: download -> open zip -> keep LatAm -> save
# ---------------------------------------------------------------------------
for zip_name, output_name in files_to_get:

    print("\n--- Working on", zip_name, "---")
    zip_path = os.path.join(download_folder, zip_name)
    output_file = os.path.join(raw_folder, output_name)

    # 4a. Download the ZIP, unless we already have a copy younger than
    #     30 days (FAO updates these files about once a year, so this keeps
    #     daily Dagster runs fast but still picks up new releases).
    zip_is_fresh = False
    if os.path.exists(zip_path):
        age_days = (time.time() - os.path.getmtime(zip_path)) / (60 * 60 * 24)
        print("ZIP already on disk, downloaded", round(age_days, 1), "days ago")
        if age_days < 30:
            zip_is_fresh = True

    if zip_is_fresh:
        print("Using the downloaded copy (delete it if you want fresh data now)")
    else:
        url = base_url + zip_name
        print("Downloading", url)
        # stream=True downloads in pieces so a big file doesn't fill memory
        response = requests.get(url, stream=True, timeout=300)
        response.raise_for_status()

        downloaded_mb = 0
        with open(zip_path, "wb") as f:
            for piece in response.iter_content(chunk_size=1024 * 1024):  # 1 MB
                f.write(piece)
                downloaded_mb = downloaded_mb + 1
                if downloaded_mb % 10 == 0:
                    print("   downloaded", downloaded_mb, "MB ...")
        print("Download finished:", downloaded_mb, "MB")

    # 4b. Inside the ZIP there is the data CSV plus small helper CSVs
    #     (flags, item codes...). The data file name ends with
    #     "(Normalized).csv".
    with zipfile.ZipFile(zip_path) as zf:
        names_inside = zf.namelist()
        print("Files inside the zip:", names_inside)

        data_csv_name = None
        for name in names_inside:
            if name.endswith("(Normalized).csv"):
                data_csv_name = name

        if data_csv_name is None:
            raise SystemExit("ERROR: could not find the data CSV inside " + zip_name)

        # 4c. The CSV has every country (millions of rows). We read it in
        #     chunks of 200,000 rows and keep only our countries from each.
        #     FAO files use "latin-1" encoding (because of accents).
        print("Reading", data_csv_name, "in chunks and keeping LatAm countries ...")
        latam_pieces = []
        chunk_number = 0

        with zf.open(data_csv_name) as csv_file:
            for chunk in pd.read_csv(csv_file, encoding="latin-1", chunksize=200_000, low_memory=False):
                chunk_number = chunk_number + 1
                only_latam = chunk[chunk["Area"].isin(faostat_names)]
                latam_pieces.append(only_latam)
                print("   chunk", chunk_number, "-> LatAm rows:", len(only_latam))

    fbs = pd.concat(latam_pieces, ignore_index=True)

    # 4d. Add the iso3 code as the first column
    fbs.insert(0, "iso3", fbs["Area"].map(faostat_name_to_iso3))

    # 4e. Quick look
    print("\nLatAm rows:", len(fbs))
    print("Columns:", list(fbs.columns))
    print("Years:", fbs["Year"].min(), "to", fbs["Year"].max())
    print("Rows per country:")
    print(fbs["Area"].value_counts())

    missing = [name for name in faostat_names if name not in set(fbs["Area"])]
    if len(missing) > 0:
        print("WARNING: these names were not found in FAOSTAT (check spelling in config):", missing)

    print("Elements (what is measured):")
    print(fbs["Element"].value_counts().head(20))

    # 4f. Save
    fbs.to_csv(output_file, index=False, encoding="utf-8")
    print("Saved to:", output_file)

print("\nDone.")
