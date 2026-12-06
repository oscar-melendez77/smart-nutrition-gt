"""
04_extract_usda_nutrients.py
----------------------------
WHAT THIS SCRIPT DOES
    For each Guatemalan staple food (maize tortilla, black beans, rice, eggs,
    ...) it searches USDA FoodData Central and saves the nutrients per 100 g
    (energy, protein, iron, zinc, vitamin A, ...) in
    data/raw/usda_nutrients_raw.csv

    These numbers will later be combined with WFP prices to calculate
    "nutrition per quetzal" (the smart score).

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

HOW TO RUN
    python 04_extract_usda_nutrients.py
"""

import os
import time
import requests
import pandas as pd

MY_API_KEY = ""   # <- option b: paste your key between the quotes

print("=" * 60)
print("STEP 4: Extract nutrients for staple foods (source: USDA FDC)")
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
# STEP 2: Output folder
# ---------------------------------------------------------------------------
project_folder = os.path.dirname(os.path.abspath(__file__))
raw_folder = os.path.join(project_folder, "data", "raw")
os.makedirs(raw_folder, exist_ok=True)
output_file = os.path.join(raw_folder, "usda_nutrients_raw.csv")

# ---------------------------------------------------------------------------
# STEP 3: The foods we want.
#   Left  = short name we will use in the project (close to WFP names)
#   Right = words to search in USDA (USDA names are in English and very
#           specific, e.g. "Beans, black, mature seeds, cooked, boiled")
# Add or change foods here freely.
# ---------------------------------------------------------------------------
staple_foods = {
    "maize_tortilla": "tortillas corn",
    "maize_grain_white": "corn white whole-kernel",
    "black_beans_dry": "beans black mature seeds raw",
    "rice_white": "rice white long-grain raw enriched",
    "eggs": "egg whole raw fresh",
    "chicken": "chicken broilers or fryers meat only raw",
    "wheat_flour": "wheat flour white all-purpose enriched",
    "sugar": "sugars granulated",
    "potatoes": "potatoes flesh and skin raw",
    "tomatoes": "tomatoes red ripe raw",
    "plantains": "plantains yellow raw",
    "bananas": "bananas raw",
    "milk_powder": "milk dry whole",
    "vegetable_oil": "oil soybean salad or cooking",
    "pasta": "pasta dry enriched",
}

# We search only in these two USDA databases. They describe generic
# foods (not brands) with nutrients per 100 g.
data_types = "Foundation,SR Legacy"

search_url = "https://api.nal.usda.gov/fdc/v1/foods/search"

# ---------------------------------------------------------------------------
# STEP 4: Search each food and keep the nutrients of the BEST match
# ---------------------------------------------------------------------------
all_rows = []

for short_name, search_words in staple_foods.items():
    print("\nSearching USDA for:", short_name, "->", repr(search_words))

    params = {
        "api_key": api_key,
        "query": search_words,
        "dataType": data_types,
        "pageSize": 5,             # top 5 matches is enough
        "requireAllWords": "true",  # every word must appear in the name
    }
    response = requests.get(search_url, params=params, timeout=60)

    if response.status_code == 429:
        print("   Too many requests (rate limit). Get your own API key!")
        break
    response.raise_for_status()

    foods_found = response.json().get("foods", [])
    if len(foods_found) == 0:
        print("   Nothing found. Try different search words for this food.")
        continue

    # Print the matches so YOU can check that #1 is the right food
    for i, food in enumerate(foods_found):
        print("   match", i + 1, ":", food["description"], "(fdcId", food["fdcId"], ")")

    best = foods_found[0]
    print("   -> using:", best["description"])

    # Each food has a list of nutrients. We save one row per nutrient
    # ("long" format), which is easy to filter/pivot later.
    for nutrient in best.get("foodNutrients", []):
        all_rows.append({
            "food": short_name,
            "search_words": search_words,
            "fdc_id": best["fdcId"],
            "usda_description": best["description"],
            "usda_data_type": best.get("dataType"),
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
    # Show energy and protein for each food as a sanity check
    key_nutrients = nutrients[nutrients["nutrient_name"].isin(["Energy", "Protein", "Iron, Fe"])]
    print("\nEnergy / protein / iron per 100 g:")
    print(key_nutrients[["food", "nutrient_name", "value_per_100g", "unit"]].to_string(index=False))

    nutrients.to_csv(output_file, index=False, encoding="utf-8")
    print("\nSaved to:", output_file)
else:
    print("Nothing to save.")

print("Done.")
