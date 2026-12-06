"""
01_transform_exchange_rates.py
------------------------------
WHAT THIS SCRIPT DOES
    Cleans the exchange rates downloaded by 01_extract/05_extract_exchange_rates.py
    and saves one tidy table:
        data/processed/exchange_rates.csv
    with one row per country and year:
        iso3, country, year, lcu_per_usd, ppp_lcu_per_intl_usd, fx_usable

    "lcu_per_usd" = how many units of local currency buy 1 US dollar.
    To convert:  usd = local_value / lcu_per_usd

    Cuba and Venezuela: their official rates are very old (1974 and 2017)
    and far from real market rates, so we mark them as NOT usable
    (fx_usable = False). For those two countries we rely on WFP's own
    USD prices instead.

HOW TO RUN (from the project folder)
    python 02_transform/01_transform_exchange_rates.py
"""

import os
import pandas as pd

print("=" * 60)
print("TRANSFORM 1: Exchange rates")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Folders and files
# ---------------------------------------------------------------------------
script_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(script_folder)
raw_file = os.path.join(project_folder, "data", "raw", "exchange_rates_latam_raw.csv")
processed_folder = os.path.join(project_folder, "data", "processed")
os.makedirs(processed_folder, exist_ok=True)
output_file = os.path.join(processed_folder, "exchange_rates.csv")

# Countries whose official rate we do NOT trust (edit if needed)
unreliable_fx_countries = ["CUB", "VEN"]

# ---------------------------------------------------------------------------
# STEP 2: Read the raw file
# ---------------------------------------------------------------------------
if not os.path.exists(raw_file):
    raise SystemExit("ERROR: raw file not found. Run 01_extract/05_extract_exchange_rates.py first.\n" + raw_file)

rates = pd.read_csv(raw_file)
print("Raw rows:", len(rates))
print("Columns:", list(rates.columns))

# ---------------------------------------------------------------------------
# STEP 3: Remove empty values and make sure types are right
# ---------------------------------------------------------------------------
rates = rates[rates["value"].notna()]
rates["year"] = rates["year"].astype(int)
rates["value"] = rates["value"].astype(float)
print("Rows with a value:", len(rates))

# ---------------------------------------------------------------------------
# STEP 4: Pivot: from "long" (one row per measure) to "wide"
#         (one row per country+year, one column per measure)
# ---------------------------------------------------------------------------
fx = rates.pivot_table(
    index=["iso3", "country", "year"],
    columns="measure",          # lcu_per_usd, ppp_lcu_per_intl_usd
    values="value",
    aggfunc="mean",
).reset_index()
fx.columns.name = None   # removes the leftover "measure" label

# If one of the two measures never came back, create the column anyway
if "lcu_per_usd" not in fx.columns:
    fx["lcu_per_usd"] = None
if "ppp_lcu_per_intl_usd" not in fx.columns:
    fx["ppp_lcu_per_intl_usd"] = None

# ---------------------------------------------------------------------------
# STEP 5: Flag which rates we can use to convert to USD
# ---------------------------------------------------------------------------
fx["fx_usable"] = fx["lcu_per_usd"].notna() & (~fx["iso3"].isin(unreliable_fx_countries))

print("\nRows per country (and latest year with a usable rate):")
for iso3 in sorted(fx["iso3"].unique()):
    one_country = fx[fx["iso3"] == iso3]
    usable = one_country[one_country["fx_usable"]]
    if len(usable) > 0:
        print("  ", iso3, "- years:", len(one_country), "- latest usable:", usable["year"].max(),
              "- rate:", round(usable.sort_values("year")["lcu_per_usd"].iloc[-1], 3))
    else:
        print("  ", iso3, "- years:", len(one_country), "- NO usable rate (we will use WFP USD prices)")

# ---------------------------------------------------------------------------
# STEP 6: Save
# ---------------------------------------------------------------------------
fx = fx[["iso3", "country", "year", "lcu_per_usd", "ppp_lcu_per_intl_usd", "fx_usable"]]
fx = fx.sort_values(["iso3", "year"])
fx.to_csv(output_file, index=False, encoding="utf-8")
print("\nSaved", len(fx), "rows to:", output_file)
print("Done.")
