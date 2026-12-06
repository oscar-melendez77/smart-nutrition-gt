"""
02_extract_faostat_food_balance.py
----------------------------------
WHAT THIS SCRIPT DOES
    Downloads FAOSTAT "Food Balance Sheets" (how much of each food a country
    produces, imports, exports and has available per person per day, in kcal,
    protein and fat) and keeps only Guatemala.

    FAOSTAT's new API asks you to register for a token, so instead we use the
    free BULK download files (big ZIP files with every country), then filter
    Guatemala ourselves.

    Two files are downloaded:
      - FoodBalanceSheets          -> new method, 2010 to latest year
      - FoodBalanceSheetsHistoric  -> old method, 1961 to 2013
    (FAO changed the method in 2010, so the two are saved separately.)

    No API key needed. The ZIPs are large (tens of MB each), so the first run
    can take a few minutes. They are kept in data/raw/_downloads so the next
    run skips the download.

HOW TO RUN
    python 02_extract_faostat_food_balance.py

OUTPUT
    data/raw/faostat_fbs_gtm_raw.csv
    data/raw/faostat_fbs_historic_gtm_raw.csv
"""

import os
import zipfile
import requests
import pandas as pd

print("=" * 60)
print("STEP 2: Extract FAOSTAT Food Balance Sheets for Guatemala")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Folders
# ---------------------------------------------------------------------------
project_folder = os.path.dirname(os.path.abspath(__file__))
raw_folder = os.path.join(project_folder, "data", "raw")
download_folder = os.path.join(raw_folder, "_downloads")   # big ZIPs go here
os.makedirs(download_folder, exist_ok=True)

country_name = "Guatemala"   # FAOSTAT "Area" name (Area Code = 89)

# ---------------------------------------------------------------------------
# STEP 2: The files we want. Each entry is:
#   (name of the zip on FAO's server, name of our output csv)
# ---------------------------------------------------------------------------
base_url = "https://bulks-faostat.fao.org/production/"

files_to_get = [
    ("FoodBalanceSheets_E_All_Data_(Normalized).zip", "faostat_fbs_gtm_raw.csv"),
    ("FoodBalanceSheetsHistoric_E_All_Data_(Normalized).zip", "faostat_fbs_historic_gtm_raw.csv"),
]

# ---------------------------------------------------------------------------
# STEP 3: For each file: download -> open zip -> keep Guatemala -> save
# ---------------------------------------------------------------------------
for zip_name, output_name in files_to_get:

    print("\n--- Working on", zip_name, "---")
    zip_path = os.path.join(download_folder, zip_name)
    output_file = os.path.join(raw_folder, output_name)

    # 3a. Download the ZIP (only if we don't already have it)
    if os.path.exists(zip_path):
        print("ZIP already downloaded, skipping download:", zip_path)
        print("(delete it if you want fresh data)")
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

    # 3b. Look inside the ZIP. It contains the data CSV plus small helper
    #     CSVs (flags, item codes...). The data file name ends with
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

        # 3c. The CSV has every country (millions of rows). We read it in
        #     chunks of 200,000 rows and keep only Guatemala rows from each.
        #     FAO files use "latin-1" encoding (because of accents).
        print("Reading", data_csv_name, "in chunks and keeping", country_name, "...")
        guatemala_pieces = []
        chunk_number = 0

        with zf.open(data_csv_name) as csv_file:
            for chunk in pd.read_csv(csv_file, encoding="latin-1", chunksize=200_000, low_memory=False):
                chunk_number = chunk_number + 1
                only_gtm = chunk[chunk["Area"] == country_name]
                guatemala_pieces.append(only_gtm)
                print("   chunk", chunk_number, "-> Guatemala rows:", len(only_gtm))

    fbs_gtm = pd.concat(guatemala_pieces, ignore_index=True)

    # 3d. Quick look
    print("\nGuatemala rows:", len(fbs_gtm))
    print("Columns:", list(fbs_gtm.columns))
    print("Years:", fbs_gtm["Year"].min(), "to", fbs_gtm["Year"].max())
    print("Elements (what is measured):")
    print(fbs_gtm["Element"].value_counts().head(20))
    print("Example items (foods):", list(fbs_gtm["Item"].unique()[:15]))

    # 3e. Save
    fbs_gtm.to_csv(output_file, index=False, encoding="utf-8")
    print("Saved to:", output_file)

print("\nDone.")
