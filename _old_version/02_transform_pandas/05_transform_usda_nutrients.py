"""
05_transform_usda_nutrients.py
------------------------------
WHAT THIS SCRIPT DOES
    Turns the long USDA table (one row per food x nutrient) into a simple
    table with ONE row per food and one column per nutrient we care about,
    all per 100 g:
        kcal, protein_g, fat_g, carbs_g, fiber_g, iron_mg, zinc_mg,
        calcium_mg, vitamin_a_ug, vitamin_c_mg, folate_ug

OUTPUT
    data/processed/usda_nutrients_per_100g.csv

HOW TO RUN (from the project folder)
    python 02_transform/05_transform_usda_nutrients.py
"""

import os
import pandas as pd

print("=" * 60)
print("TRANSFORM 5: USDA nutrients per 100 g")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Folders and files
# ---------------------------------------------------------------------------
script_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(script_folder)
raw_file = os.path.join(project_folder, "data", "raw", "usda_nutrients_raw.csv")
processed_folder = os.path.join(project_folder, "data", "processed")
os.makedirs(processed_folder, exist_ok=True)
output_file = os.path.join(processed_folder, "usda_nutrients_per_100g.csv")

if not os.path.exists(raw_file):
    raise SystemExit("ERROR: run 01_extract/04_extract_usda_nutrients.py first. Missing: " + raw_file)

# ---------------------------------------------------------------------------
# STEP 2: Which nutrients we keep.
#   (USDA name, USDA unit) -> our column name
#   Energy appears twice (KCAL and kJ); we keep only KCAL.
# ---------------------------------------------------------------------------
nutrients_to_keep = {
    ("Energy", "KCAL"): "kcal",
    ("Protein", "G"): "protein_g",
    ("Total lipid (fat)", "G"): "fat_g",
    ("Carbohydrate, by difference", "G"): "carbs_g",
    ("Fiber, total dietary", "G"): "fiber_g",
    ("Iron, Fe", "MG"): "iron_mg",
    ("Zinc, Zn", "MG"): "zinc_mg",
    ("Calcium, Ca", "MG"): "calcium_mg",
    ("Vitamin A, RAE", "UG"): "vitamin_a_ug",
    ("Vitamin C, total ascorbic acid", "MG"): "vitamin_c_mg",
    ("Folate, total", "UG"): "folate_ug",
}

# ---------------------------------------------------------------------------
# STEP 3: Read, label the rows we want, drop the rest
# ---------------------------------------------------------------------------
usda = pd.read_csv(raw_file)
print("Raw rows:", len(usda))

usda["unit_upper"] = usda["unit"].astype(str).str.upper()
usda["column_name"] = None
for (nutrient_name, unit), column_name in nutrients_to_keep.items():
    is_this = (usda["nutrient_name"] == nutrient_name) & (usda["unit_upper"] == unit)
    usda.loc[is_this, "column_name"] = column_name

usda = usda[usda["column_name"].notna()]
print("Rows kept:", len(usda))

# ---------------------------------------------------------------------------
# STEP 4: Pivot: one row per food
# ---------------------------------------------------------------------------
per_100g = usda.pivot_table(
    index=["food", "fdc_id", "usda_description"],
    columns="column_name",
    values="value_per_100g",
    aggfunc="first",
).reset_index()
per_100g.columns.name = None

# Make sure every nutrient column exists (even if USDA didn't return it)
for column_name in nutrients_to_keep.values():
    if column_name not in per_100g.columns:
        per_100g[column_name] = None
        print("WARNING: no data at all for", column_name)

print("\nFoods:", len(per_100g))
print(per_100g[["food", "kcal", "protein_g", "iron_mg", "zinc_mg", "vitamin_a_ug"]].to_string(index=False))

missing_kcal = per_100g[per_100g["kcal"].isna()]["food"].tolist()
if len(missing_kcal) > 0:
    print("\nWARNING: foods without kcal:", missing_kcal)

# ---------------------------------------------------------------------------
# STEP 5: Save
# ---------------------------------------------------------------------------
per_100g.to_csv(output_file, index=False, encoding="utf-8")
print("\nSaved to:", output_file)
print("Done.")
