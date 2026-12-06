"""
03_transform_faostat.py
-----------------------
WHAT THIS SCRIPT DOES
    Joins the two FAOSTAT Food Balance files into ONE time series and keeps
    only what we need: food available per person per day.

    - Historic file (old method): we use years up to 2009
    - New file (new method):      we use years from 2010 on
    A "method" column says which one each row comes from, so charts can
    mark the change in 2010.

OUTPUT
    data/processed/faostat_food_supply.csv
        one row per country + food item + year
        columns: kcal_per_capita_day, protein_g_per_capita_day,
                 fat_g_per_capita_day, food_kg_per_capita_year
    data/processed/faostat_country_totals.csv
        only the "Grand Total" item: the whole diet per country and year

HOW TO RUN (from the project folder)
    python 02_transform/03_transform_faostat.py
"""

import os
import pandas as pd

print("=" * 60)
print("TRANSFORM 3: FAOSTAT food supply per person")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Folders and files
# ---------------------------------------------------------------------------
script_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(script_folder)
raw_folder = os.path.join(project_folder, "data", "raw")
new_file = os.path.join(raw_folder, "faostat_fbs_latam_raw.csv")
historic_file = os.path.join(raw_folder, "faostat_fbs_historic_latam_raw.csv")
processed_folder = os.path.join(project_folder, "data", "processed")
os.makedirs(processed_folder, exist_ok=True)
items_output = os.path.join(processed_folder, "faostat_food_supply.csv")
totals_output = os.path.join(processed_folder, "faostat_country_totals.csv")

# The 4 measures we keep, and the short column name we give each one
elements_to_keep = {
    "Food supply (kcal/capita/day)": "kcal_per_capita_day",
    "Protein supply quantity (g/capita/day)": "protein_g_per_capita_day",
    "Fat supply quantity (g/capita/day)": "fat_g_per_capita_day",
    "Food supply quantity (kg/capita/yr)": "food_kg_per_capita_year",
}

# Only these columns are needed (makes reading faster and lighter)
columns_to_read = ["iso3", "Area", "Item Code", "Item", "Element", "Year", "Value"]

# ---------------------------------------------------------------------------
# STEP 2: Read both files, keep our elements, and cut the years
# ---------------------------------------------------------------------------
pieces = []

for file_path, method, first_year, last_year in [
    (historic_file, "historic (before 2010)", 1900, 2009),
    (new_file, "new (2010 on)", 2010, 2100),
]:
    print("\nReading", file_path)
    if not os.path.exists(file_path):
        print("   WARNING: file not found, skipping. Run 01_extract/02_extract_faostat_food_balance.py")
        continue

    table = pd.read_csv(file_path, usecols=columns_to_read, low_memory=False)
    print("   rows:", len(table))

    table = table[table["Element"].isin(elements_to_keep.keys())]
    table = table[(table["Year"] >= first_year) & (table["Year"] <= last_year)]
    table["method"] = method
    print("   rows kept (our 4 elements, years", table["Year"].min(), "to", str(table["Year"].max()) + "):", len(table))
    pieces.append(table)

if len(pieces) == 0:
    raise SystemExit("ERROR: no FAOSTAT files found.")

fbs = pd.concat(pieces, ignore_index=True)

# ---------------------------------------------------------------------------
# STEP 3: Pivot: one column per element (instead of one row per element)
# ---------------------------------------------------------------------------
fbs["measure"] = fbs["Element"].map(elements_to_keep)

food_supply = fbs.pivot_table(
    index=["iso3", "Area", "Item Code", "Item", "Year", "method"],
    columns="measure",
    values="Value",
    aggfunc="sum",
).reset_index()
food_supply.columns.name = None

food_supply = food_supply.rename(columns={
    "Area": "country",
    "Item Code": "item_code",
    "Item": "item",
    "Year": "year",
})
print("\nRows after pivot (country x item x year):", len(food_supply))

# ---------------------------------------------------------------------------
# STEP 4: Country totals: the item called "Grand Total" = the whole diet
# ---------------------------------------------------------------------------
totals = food_supply[food_supply["item"] == "Grand Total"].copy()
totals = totals.drop(columns=["item_code", "item"])
print("Country-year totals:", len(totals))

print("\nKcal per person per day, latest year per country:")
latest = totals.sort_values("year").groupby("iso3").tail(1).sort_values("kcal_per_capita_day")
print(latest[["country", "year", "kcal_per_capita_day", "protein_g_per_capita_day"]].to_string(index=False))

# Check for the 2009 -> 2010 jump (method change), Guatemala as example
gtm = totals[(totals["iso3"] == "GTM") & (totals["year"].between(2007, 2012))]
print("\nGuatemala around the method change (2007-2012):")
print(gtm[["year", "method", "kcal_per_capita_day"]].to_string(index=False))

# ---------------------------------------------------------------------------
# STEP 5: Save
# ---------------------------------------------------------------------------
food_supply.to_csv(items_output, index=False, encoding="utf-8")
totals.to_csv(totals_output, index=False, encoding="utf-8")
print("\nSaved:", items_output)
print("Saved:", totals_output)
print("Done.")
