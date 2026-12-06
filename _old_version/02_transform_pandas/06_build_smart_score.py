"""
06_build_smart_score.py
-----------------------
WHAT THIS SCRIPT DOES
    The heart of the project. For every country, food and month it answers:
    "How much nutrition does 1 US dollar buy?"

    It joins:
      - WFP monthly prices in USD per kg  (from 02_transform_wfp_prices.py)
      - USDA nutrients per 100 g          (from 05_transform_usda_nutrients.py)

    and calculates, per 1 USD:
      kcal_per_usd, protein_g_per_usd, iron_mg_per_usd, zinc_mg_per_usd,
      vitamin_a_ug_per_usd

    To compare such different nutrients we use "share of an adult's daily
    need per USD". Example: if 1 USD buys 4,000 kcal of maize, that's
    4000 / 2000 = 2.0 days of energy per dollar.

    SMART SCORE = average of the daily-need shares for kcal, protein and iron.
      Higher = more nutrition per dollar.
    (Edit the daily_needs and score_nutrients below to change the formula.)

    Note: nutrients are for the food as sold (e.g. dry beans, raw rice).

OUTPUT
    data/processed/smart_score_monthly.csv   (every country x food x month)
    data/processed/smart_score_latest.csv    (average of the last 12 months
                                              with data, per country x food)

HOW TO RUN (from the project folder)
    python 02_transform/06_build_smart_score.py
"""

import os
import pandas as pd

print("=" * 60)
print("TRANSFORM 6: Smart score (nutrition per US dollar)")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Folders and files
# ---------------------------------------------------------------------------
script_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(script_folder)
processed_folder = os.path.join(project_folder, "data", "processed")
prices_file = os.path.join(processed_folder, "wfp_prices_monthly.csv")
nutrients_file = os.path.join(processed_folder, "usda_nutrients_per_100g.csv")
monthly_output = os.path.join(processed_folder, "smart_score_monthly.csv")
latest_output = os.path.join(processed_folder, "smart_score_latest.csv")

for needed in [prices_file, nutrients_file]:
    if not os.path.exists(needed):
        raise SystemExit("ERROR: missing " + needed + "\nRun the earlier transform scripts first.")

# ---------------------------------------------------------------------------
# STEP 2: Settings
#   Daily needs of an adult (approximate reference values).
#   Iron 18 mg is the reference for women 19-50, the group most at risk.
# ---------------------------------------------------------------------------
daily_needs = {
    "kcal": 2000,
    "protein_g": 50,
    "iron_mg": 18,
    "zinc_mg": 11,
    "vitamin_a_ug": 900,
}
score_nutrients = ["kcal", "protein_g", "iron_mg"]   # used in the smart score

# ---------------------------------------------------------------------------
# STEP 3: Read and join prices with nutrients
# ---------------------------------------------------------------------------
prices = pd.read_csv(prices_file)
nutrients = pd.read_csv(nutrients_file)
print("Monthly price rows:", len(prices))
print("Foods with nutrients:", len(nutrients))

prices = prices[prices["usda_food"].notna()]
print("Price rows with a USDA match:", len(prices))

nutrient_columns = ["food"] + list(daily_needs.keys())
scores = prices.merge(nutrients[nutrient_columns], left_on="usda_food", right_on="food", how="inner")
scores = scores.drop(columns=["food"])
print("Rows after join:", len(scores))

# We use the MEDIAN market price (less affected by one odd market)
scores["usd_per_kg"] = scores["usd_per_kg_median"]

# ---------------------------------------------------------------------------
# STEP 4: Nutrition per 1 USD
#   nutrients are per 100 g -> x10 gives per kg
#   per USD = (per kg) / (USD per kg)
# ---------------------------------------------------------------------------
for nutrient in daily_needs:
    per_kg = scores[nutrient] * 10
    scores[nutrient + "_per_usd"] = per_kg / scores["usd_per_kg"]
    scores[nutrient + "_daily_needs_per_usd"] = scores[nutrient + "_per_usd"] / daily_needs[nutrient]

# Handy extra: what does 1000 kcal of this food cost?
scores["usd_per_1000_kcal"] = 1000 / scores["kcal_per_usd"]

# ---------------------------------------------------------------------------
# STEP 5: The smart score = average of the daily-need shares
# ---------------------------------------------------------------------------
share_columns = [n + "_daily_needs_per_usd" for n in score_nutrients]
scores["smart_score"] = scores[share_columns].mean(axis=1)

# Rank inside each country + month (1 = best value food that month)
scores["rank_in_country_month"] = scores.groupby(["iso3", "month"])["smart_score"].rank(ascending=False, method="min")

# ---------------------------------------------------------------------------
# STEP 6: "Latest" table: last 12 months with data, per country + food
# ---------------------------------------------------------------------------
scores["month_date"] = pd.to_datetime(scores["month"])
last_month_per_country = scores.groupby("iso3")["month_date"].transform("max")
recent = scores[scores["month_date"] > last_month_per_country - pd.DateOffset(months=12)]

latest = recent.groupby(["iso3", "country", "commodity", "usda_food"]).agg(
    last_month=("month", "max"),
    months_of_data=("month", "nunique"),
    usd_per_kg=("usd_per_kg", "mean"),
    kcal_per_usd=("kcal_per_usd", "mean"),
    protein_g_per_usd=("protein_g_per_usd", "mean"),
    iron_mg_per_usd=("iron_mg_per_usd", "mean"),
    usd_per_1000_kcal=("usd_per_1000_kcal", "mean"),
    smart_score=("smart_score", "mean"),
).reset_index()
latest["rank_in_country"] = latest.groupby("iso3")["smart_score"].rank(ascending=False, method="min")
latest = latest.sort_values(["iso3", "rank_in_country"])

print("\nGuatemala, best value foods (latest 12 months of data):")
print(latest[latest["iso3"] == "GTM"][["commodity", "usd_per_kg", "kcal_per_usd", "protein_g_per_usd", "iron_mg_per_usd", "smart_score"]].round(2).to_string(index=False))

print("\nBest food per country:")
best = latest[latest["rank_in_country"] == 1]
print(best[["country", "commodity", "last_month", "smart_score"]].round(2).to_string(index=False))

# ---------------------------------------------------------------------------
# STEP 7: Save
# ---------------------------------------------------------------------------
scores = scores.drop(columns=["month_date"])
scores.to_csv(monthly_output, index=False, encoding="utf-8")
latest.to_csv(latest_output, index=False, encoding="utf-8")
print("\nSaved:", monthly_output)
print("Saved:", latest_output)
print("Done.")
