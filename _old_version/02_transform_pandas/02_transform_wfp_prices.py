"""
02_transform_wfp_prices.py
--------------------------
WHAT THIS SCRIPT DOES
    Cleans WFP food prices and turns them into ONE comparable number:
    the average RETAIL price in US DOLLARS PER KG, per country, food and month.

    Steps:
      1. keep retail prices only (not wholesale), and drop forecasts
      2. get a USD price for every row (WFP's usdprice, or our exchange rates)
      3. convert every unit (KG, Pound, 100 KG, Dozen, L...) to "per kg"
      4. match each WFP commodity to one of our USDA foods
         (rules in config/commodity_mapping.csv)
      5. average per country + food + month

OUTPUT
    data/processed/wfp_prices_monthly.csv
    data/processed/wfp_unmapped_commodities.csv   (foods we couldn't match;
                                                   add rules to the mapping!)

HOW TO RUN (from the project folder)
    python 02_transform/02_transform_wfp_prices.py
"""

import os
import re
import pandas as pd

print("=" * 60)
print("TRANSFORM 2: WFP prices -> USD per kg, monthly")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Folders and files
# ---------------------------------------------------------------------------
script_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(script_folder)
raw_file = os.path.join(project_folder, "data", "raw", "wfp_prices_latam_raw.csv")
fx_file = os.path.join(project_folder, "data", "processed", "exchange_rates.csv")
mapping_file = os.path.join(project_folder, "config", "commodity_mapping.csv")
processed_folder = os.path.join(project_folder, "data", "processed")
os.makedirs(processed_folder, exist_ok=True)
output_file = os.path.join(processed_folder, "wfp_prices_monthly.csv")
unmapped_file = os.path.join(processed_folder, "wfp_unmapped_commodities.csv")

if not os.path.exists(raw_file):
    raise SystemExit("ERROR: run 01_extract/01_extract_wfp_prices.py first. Missing: " + raw_file)
if not os.path.exists(fx_file):
    raise SystemExit("ERROR: run 02_transform/01_transform_exchange_rates.py first. Missing: " + fx_file)

# ---------------------------------------------------------------------------
# STEP 2: Read the raw prices
# ---------------------------------------------------------------------------
prices = pd.read_csv(raw_file, low_memory=False)
print("Raw rows:", len(prices))
print("Columns:", list(prices.columns))

# Make the text columns we filter on lowercase and without extra spaces
prices["pricetype_clean"] = prices["pricetype"].astype(str).str.strip().str.lower()
prices["unit_clean"] = prices["unit"].astype(str).str.strip()
prices["commodity_clean"] = prices["commodity"].astype(str).str.strip().str.lower()

# ---------------------------------------------------------------------------
# STEP 3: Keep only retail prices (what families pay) and no forecasts
# ---------------------------------------------------------------------------
print("\nPrice types found:", prices["pricetype_clean"].value_counts().to_dict())
prices = prices[prices["pricetype_clean"] == "retail"]
print("Rows after keeping Retail:", len(prices))

if "priceflag" in prices.columns:
    print("Price flags found:", prices["priceflag"].value_counts().to_dict())
    prices = prices[~prices["priceflag"].astype(str).str.contains("forecast", case=False)]
    print("Rows after removing forecasts:", len(prices))

# ---------------------------------------------------------------------------
# STEP 4: Dates -> year and month
# ---------------------------------------------------------------------------
prices["date"] = pd.to_datetime(prices["date"], errors="coerce")
prices = prices[prices["date"].notna()]
prices["year"] = prices["date"].dt.year
prices["month"] = prices["date"].dt.to_period("M").dt.to_timestamp()   # e.g. 2024-03-01

# ---------------------------------------------------------------------------
# STEP 5: Get a price in USD for every row
#   a) WFP's own "usdprice" column (best: WFP used the rate of that month)
#   b) if missing: local price / our yearly exchange rate
#   c) if the currency is already USD: the price itself
# ---------------------------------------------------------------------------
prices["price"] = pd.to_numeric(prices["price"], errors="coerce")
prices["usdprice"] = pd.to_numeric(prices["usdprice"], errors="coerce")

fx = pd.read_csv(fx_file)
fx = fx[fx["fx_usable"] == True][["iso3", "year", "lcu_per_usd"]]
prices = prices.merge(fx, on=["iso3", "year"], how="left")

prices["usd_source"] = None
prices.loc[prices["usdprice"].notna(), "usd_source"] = "wfp"

is_usd_currency = prices["currency"].astype(str).str.upper() == "USD"
fill_with_usd_currency = prices["usdprice"].isna() & is_usd_currency
prices.loc[fill_with_usd_currency, "usdprice"] = prices.loc[fill_with_usd_currency, "price"]
prices.loc[fill_with_usd_currency, "usd_source"] = "already_usd"

fill_with_fx = prices["usdprice"].isna() & prices["lcu_per_usd"].notna()
prices.loc[fill_with_fx, "usdprice"] = prices.loc[fill_with_fx, "price"] / prices.loc[fill_with_fx, "lcu_per_usd"]
prices.loc[fill_with_fx, "usd_source"] = "world_bank_fx"

print("\nWhere the USD price comes from:")
print(prices["usd_source"].value_counts(dropna=False))
prices = prices[prices["usdprice"].notna() & (prices["usdprice"] > 0)]
print("Rows with a USD price:", len(prices))

# ---------------------------------------------------------------------------
# STEP 6: Convert units to kg
#   We look at every different unit text once and decide how many kg it is.
#   Examples:  "KG" -> 1   "100 KG" -> 100   "Pound" -> 0.4536
#              "500 G" -> 0.5   "L" -> 1 (we treat 1 litre ~ 1 kg)
#              "Dozen" / "12 pcs" / "Unit" -> eggs only (1 egg ~ 0.05 kg)
#   Units we can't convert are printed and dropped.
# ---------------------------------------------------------------------------
kg_per_word = {
    "kg": 1.0, "kilogram": 1.0, "kilo": 1.0,
    "g": 0.001, "gr": 0.001, "gram": 0.001, "grams": 0.001,
    "pound": 0.4536, "pounds": 0.4536, "lb": 0.4536, "lbs": 0.4536, "libra": 0.4536,
    "ounce": 0.02835, "oz": 0.02835,
    "quintal": 45.36,          # in Central America 1 quintal = 100 pounds
    "arroba": 11.34,           # 25 pounds
    "l": 1.0, "litre": 1.0, "liter": 1.0, "ml": 0.001,
    "gallon": 3.785,
}
egg_kg = 0.05   # one egg weighs about 50 g

unit_to_kg = {}        # will hold: unit text -> kg (for non-egg foods)
egg_unit_to_kg = {}    # will hold: unit text -> kg (for eggs)
unknown_units = []

for unit_text in prices["unit_clean"].unique():
    text = unit_text.lower().replace(",", ".")
    # find a number at the start, e.g. "100 KG" -> 100 ; "KG" -> 1
    number_match = re.match(r"^\s*([0-9]*\.?[0-9]+)\s*(.*)$", text)
    if number_match:
        amount = float(number_match.group(1))
        word = number_match.group(2).strip()
    else:
        amount = 1.0
        word = text.strip()

    if word in kg_per_word:
        unit_to_kg[unit_text] = amount * kg_per_word[word]
        egg_unit_to_kg[unit_text] = amount * kg_per_word[word]
    elif word in ["dozen", "dozens"]:
        egg_unit_to_kg[unit_text] = amount * 12 * egg_kg
    elif word in ["unit", "units", "pcs", "pc", "piece", "pieces", "unidad"]:
        egg_unit_to_kg[unit_text] = amount * egg_kg
    elif word == "cubeta" or word == "tray":
        egg_unit_to_kg[unit_text] = amount * 30 * egg_kg   # a tray holds 30 eggs
    else:
        unknown_units.append(unit_text)

print("\nUnits we can convert:", unit_to_kg)
print("Egg units we can convert:", egg_unit_to_kg)
print("Units we CANNOT convert (rows dropped):", unknown_units)

is_egg = prices["commodity_clean"].str.contains(r"\beggs?\b", regex=True)
prices["kg_per_unit"] = prices["unit_clean"].map(unit_to_kg)
prices.loc[is_egg, "kg_per_unit"] = prices.loc[is_egg, "unit_clean"].map(egg_unit_to_kg)

prices = prices[prices["kg_per_unit"].notna() & (prices["kg_per_unit"] > 0)]
prices["usd_per_kg"] = prices["usdprice"] / prices["kg_per_unit"]
print("Rows after unit conversion:", len(prices))

# ---------------------------------------------------------------------------
# STEP 7: Match WFP commodities to USDA foods
#   config/commodity_mapping.csv has rules (regular-expression patterns).
#   They are checked from top to bottom; the FIRST rule that matches wins.
#   An empty usda_food means "ignore this commodity".
# ---------------------------------------------------------------------------
mapping = pd.read_csv(mapping_file).fillna("")

commodity_to_food = {}
for commodity in prices["commodity_clean"].unique():
    commodity_to_food[commodity] = None
    for _, rule in mapping.iterrows():
        if re.search(rule["pattern"], commodity):
            commodity_to_food[commodity] = rule["usda_food"] if rule["usda_food"] != "" else None
            break

prices["usda_food"] = prices["commodity_clean"].map(commodity_to_food)

print("\nCommodity -> USDA food matches:")
for commodity in sorted(commodity_to_food):
    print("   ", commodity, "->", commodity_to_food[commodity])

unmapped = prices[prices["usda_food"].isna()].groupby(["commodity"]).size().reset_index(name="rows")
unmapped = unmapped.sort_values("rows", ascending=False)
unmapped.to_csv(unmapped_file, index=False, encoding="utf-8")
print("\nCommodities without a USDA match:", len(unmapped), "(saved to", unmapped_file + ")")

# ---------------------------------------------------------------------------
# STEP 8: Remove crazy prices (typos in the source).
#   For each country + commodity we drop prices more than 5x above or below
#   the median.
# ---------------------------------------------------------------------------
median_price = prices.groupby(["iso3", "commodity"])["usd_per_kg"].transform("median")
before = len(prices)
prices = prices[(prices["usd_per_kg"] <= median_price * 5) & (prices["usd_per_kg"] >= median_price / 5)]
print("Removed outliers:", before - len(prices))

# ---------------------------------------------------------------------------
# STEP 9: Monthly average per country + commodity
#   (we keep the original commodity name too, so "Maize (white)" and
#    "Maize (yellow)" stay separate rows)
# ---------------------------------------------------------------------------
monthly = prices.groupby(["iso3", "country", "commodity", "usda_food", "month"], dropna=False).agg(
    usd_per_kg_mean=("usd_per_kg", "mean"),
    usd_per_kg_median=("usd_per_kg", "median"),
    markets=("market", "nunique"),
    observations=("usd_per_kg", "size"),
).reset_index()

monthly["year"] = monthly["month"].dt.year
monthly["month"] = monthly["month"].dt.strftime("%Y-%m-%d")

print("\nMonthly rows:", len(monthly))
print("Countries:", sorted(monthly["iso3"].unique()))
print("\nExample: Guatemala, latest 10 rows")
print(monthly[monthly["iso3"] == "GTM"].sort_values("month").tail(10).to_string(index=False))

# ---------------------------------------------------------------------------
# STEP 10: Save
# ---------------------------------------------------------------------------
monthly.to_csv(output_file, index=False, encoding="utf-8")
print("\nSaved to:", output_file)
print("Done.")
