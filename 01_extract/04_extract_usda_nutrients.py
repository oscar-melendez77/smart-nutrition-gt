"""
04_extract_usda_nutrients.py
----------------------------
WHAT THIS SCRIPT DOES
    For each staple food eaten across Latin America (maize tortilla, beans,
    rice, eggs, cassava, ...) it searches USDA FoodData Central and saves the
    nutrients per 100 g (energy, protein, iron, zinc, vitamin A, ...) in
        data/raw/usda_nutrients_raw.csv

    Nutrients don't depend on the country, so one list serves all of LatAm.
    Later these numbers are combined with WFP prices in USD to calculate
    "nutrition per dollar" (the smart score).

YOU NEED A FREE API KEY (2 minutes):
    1. Go to https://fdc.nal.usda.gov/api-key-signup
    2. Fill in name + email, and the key arrives by email.
    3. Give it to the script in ONE of these two ways:
       a) Windows environment variable (recommended, keeps it out of code):
              setx USDA_API_KEY "paste-your-key-here"
          then CLOSE and reopen the terminal.
       b) Or paste it in the line  MY_API_KEY = ""  just below.
    If you do neither, the script uses "DEMO_KEY", which works but only
    allows a few requests per hour.

HOW TO RUN (from the project folder)
    python 01_extract/04_extract_usda_nutrients.py
"""

import os
import time
import requests
import pandas as pd

MY_API_KEY = ""   # <- option b: paste your key between the quotes

print("=" * 60)
print("EXTRACT 4: Nutrients for staple foods (source: USDA FDC)")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Get the API key
# ---------------------------------------------------------------------------
api_key = os.environ.get("USDA_API_KEY")   # option a (environment variable)
if not api_key:
    api_key = MY_API_KEY                     # option b (line above)
if not api_key:
    api_key = "DEMO_KEY"
    print("WARNING: no API key found, using DEMO_KEY (very limited).")
    print("         See the instructions at the top of this file.")
else:
    print("API key found.")

# ---------------------------------------------------------------------------
# STEP 2: Folders
# ---------------------------------------------------------------------------
script_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(script_folder)
raw_folder = os.path.join(project_folder, "data", "raw")
os.makedirs(raw_folder, exist_ok=True)
output_file = os.path.join(raw_folder, "usda_nutrients_raw.csv")

# ---------------------------------------------------------------------------
# STEP 3: The foods we want, read from config/usda_foods.csv
#   food          -> short name used in the project
#   search_words  -> words to search in USDA
#   fdc_id        -> USDA's ID for the exact food we want ("pinned").
#                    Leave it empty to let the script pick the first match
#                    that has an energy (kcal) value.
#
# The same file is used by the daily update check (00_check), so edit foods THERE.
# Tip: look at the dbt table marts.wfp_unmapped_commodities for foods to add.
# ---------------------------------------------------------------------------
foods_config = pd.read_csv(os.path.join(project_folder, "config", "usda_foods.csv"))

staple_foods = {}
for _, row in foods_config.iterrows():
    if pd.isna(row["fdc_id"]):
        pinned_id = None
    else:
        pinned_id = int(row["fdc_id"])
    staple_foods[row["food"]] = (row["search_words"], pinned_id)

print("Foods in config:", len(staple_foods))

# We search only in these two USDA databases. They describe generic
# foods (not brands) with nutrients per 100 g.
data_types = "Foundation,SR Legacy"

search_url = "https://api.nal.usda.gov/fdc/v1/foods/search"

# ---------------------------------------------------------------------------
# STEP 4: Search each food and keep the nutrients of the chosen match
# ---------------------------------------------------------------------------
all_rows = []

for short_name, (search_words, pinned_id) in staple_foods.items():
    print("\nSearching USDA for:", short_name, "->", repr(search_words), "| pinned fdcId:", pinned_id)

    params = {
        "api_key": api_key,
        "query": search_words,
        "dataType": data_types,
        "pageSize": 10,             # top 10 matches is enough
        "requireAllWords": "true",  # every word must appear in the name
    }
    response = requests.get(search_url, params=params, timeout=60)

    if response.status_code == 429:
        # Stop WITHOUT saving: a half-finished file would replace the good one
        raise SystemExit("ERROR: USDA says too many requests (rate limit). "
                         "Set your own USDA_API_KEY (see the top of this file). "
                         "The old usda_nutrients_raw.csv was NOT changed.")
    response.raise_for_status()

    foods_found = response.json().get("foods", [])
    if len(foods_found) == 0:
        print("   Nothing found. Try different search words for this food.")
        continue

    # Print the matches so YOU can check them
    for i, food in enumerate(foods_found):
        print("   match", i + 1, ":", food["description"], "(fdcId", food["fdcId"], ")")

    # 4a. Choose the food:
    #     1st choice: the pinned fdcId, if it is in the results
    #     2nd choice: the first match that has an Energy value in kcal
    #     3rd choice: simply the first match
    chosen = None

    if pinned_id is not None:
        for food in foods_found:
            if food["fdcId"] == pinned_id:
                chosen = food
        if chosen is None:
            print("   WARNING: pinned fdcId", pinned_id, "was not in the results.")

    if chosen is None:
        for food in foods_found:
            has_kcal = False
            for nutrient in food.get("foodNutrients", []):
                if nutrient.get("nutrientName") == "Energy" and nutrient.get("unitName") == "KCAL":
                    has_kcal = True
            if has_kcal and chosen is None:
                chosen = food

    if chosen is None:
        chosen = foods_found[0]
        print("   WARNING: no match has an energy (kcal) value.")

    print("   -> using:", chosen["description"], "(fdcId", chosen["fdcId"], ")")

    # 4b. One row per nutrient ("long" format): easy to filter/pivot later.
    for nutrient in chosen.get("foodNutrients", []):
        all_rows.append({
            "food": short_name,
            "search_words": search_words,
            "fdc_id": chosen["fdcId"],
            "usda_description": chosen["description"],
            "usda_data_type": chosen.get("dataType"),
            "nutrient_id": nutrient.get("nutrientId"),
            "nutrient_name": nutrient.get("nutrientName"),
            "unit": nutrient.get("unitName"),
            "value_per_100g": nutrient.get("value"),
        })

    time.sleep(1)   # be polite to the API: wait 1 second between searches

# ---------------------------------------------------------------------------
# STEP 5: Table, quick check and save
# ---------------------------------------------------------------------------
nutrients = pd.DataFrame(all_rows)
print("\nTotal rows (food x nutrient):", len(nutrients))

if len(nutrients) > 0:
    # Energy comes twice (kcal and kJ). We show only kcal here.
    is_kcal = (nutrients["nutrient_name"] == "Energy") & (nutrients["unit"] == "KCAL")
    is_protein = nutrients["nutrient_name"] == "Protein"
    is_iron = nutrients["nutrient_name"] == "Iron, Fe"
    key_nutrients = nutrients[is_kcal | is_protein | is_iron]

    # pivot = one row per food, one column per nutrient
    summary = key_nutrients.pivot_table(index="food", columns="nutrient_name", values="value_per_100g")
    print("\nPer 100 g (Energy in kcal, Protein in g, Iron in mg):")
    print(summary.to_string())

    foods_without_kcal = [f for f in staple_foods if f not in set(nutrients[is_kcal]["food"])]
    if len(foods_without_kcal) > 0:
        print("\nWARNING: these foods have no kcal value:", foods_without_kcal)

    # Every food in the config must be here, otherwise don't save
    # (so a bad run never replaces a complete file with a partial one)
    foods_missing = [f for f in staple_foods if f not in set(nutrients["food"])]
    if len(foods_missing) > 0:
        raise SystemExit("ERROR: no USDA data for " + str(foods_missing) +
                         ". The old usda_nutrients_raw.csv was NOT changed.")

    nutrients.to_csv(output_file, index=False, encoding="utf-8")
    print("\nSaved to:", output_file)
else:
    raise SystemExit("ERROR: USDA returned nothing. The old usda_nutrients_raw.csv was NOT changed.")

print("Done.")
