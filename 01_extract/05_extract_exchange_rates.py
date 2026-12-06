"""
05_extract_exchange_rates.py
----------------------------
WHAT THIS SCRIPT DOES
    Downloads yearly exchange rates for every Latin American country in
    config/latam_countries.csv from the World Bank API, and saves them in:
        data/raw/exchange_rates_latam_raw.csv

    WHY: the whole project is shown in US dollars. WFP prices already have a
    USD column, but any other number in local currency (for example a price
    you add yourself in quetzales) needs this table to convert it:

        value_in_usd = value_in_local_currency / lcu_per_usd

    Two indicators are downloaded:
      PA.NUS.FCRF -> Official exchange rate (local currency units per US$,
                     yearly average). Example: Guatemala ~ 7.8 GTQ per USD.
      PA.NUS.PPP  -> PPP conversion factor (local currency per international
                     $). Useful later to compare "what money can buy" between
                     countries, since 1 USD buys more food in some countries.

    No API key needed.

HOW TO RUN (from the project folder)
    python 01_extract/05_extract_exchange_rates.py
"""

import os
import requests
import pandas as pd

print("=" * 60)
print("EXTRACT 5: Exchange rates, local currency per USD (World Bank)")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Folders
# ---------------------------------------------------------------------------
script_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(script_folder)
raw_folder = os.path.join(project_folder, "data", "raw")
os.makedirs(raw_folder, exist_ok=True)
output_file = os.path.join(raw_folder, "exchange_rates_latam_raw.csv")

# ---------------------------------------------------------------------------
# STEP 2: Countries (joined with ";" for the API)
# ---------------------------------------------------------------------------
countries = pd.read_csv(os.path.join(project_folder, "config", "latam_countries.csv"))
country_codes_text = ";".join(countries["iso3"])

indicators = {
    "PA.NUS.FCRF": "lcu_per_usd",          # official exchange rate
    "PA.NUS.PPP": "ppp_lcu_per_intl_usd",  # PPP conversion factor (GDP)
}

# ---------------------------------------------------------------------------
# STEP 3: Download each indicator (all pages)
# ---------------------------------------------------------------------------
all_rows = []

for indicator_code in indicators:
    short_name = indicators[indicator_code]
    print("\nDownloading", indicator_code, "->", short_name)

    url = "https://api.worldbank.org/v2/country/" + country_codes_text + "/indicator/" + indicator_code

    page = 1
    total_pages = 1
    while page <= total_pages:
        params = {"format": "json", "per_page": 5000, "page": page}
        response = requests.get(url, params=params, timeout=60)
        response.raise_for_status()
        answer = response.json()

        if len(answer) < 2 or answer[1] is None:
            print("   No data returned. Skipping.")
            break

        total_pages = answer[0]["pages"]
        for point in answer[1]:
            all_rows.append({
                "iso3": point["countryiso3code"],
                "country": point["country"]["value"],
                "indicator_code": indicator_code,
                "measure": short_name,
                "year": point["date"],
                "value": point["value"],
            })
        print("   page", page, "of", total_pages, "-", len(answer[1]), "rows")
        page = page + 1

# ---------------------------------------------------------------------------
# STEP 4: Table and a quick check: latest official rate per country
# ---------------------------------------------------------------------------
rates = pd.DataFrame(all_rows)
print("\nTotal rows:", len(rates))

official = rates[(rates["measure"] == "lcu_per_usd") & (rates["value"].notna())]
latest = official.sort_values("year").groupby("country").tail(1).sort_values("country")
print("\nLatest official exchange rate (local currency per 1 USD):")
print(latest[["country", "year", "value"]].to_string(index=False))

# Countries using the US dollar (Ecuador, El Salvador, Panama) should show
# 1.0 or be empty. Venezuela's official rate is often missing or unreliable:
# for Venezuela, rely on WFP's usdprice column instead.

# ---------------------------------------------------------------------------
# STEP 5: Save
# ---------------------------------------------------------------------------
rates.to_csv(output_file, index=False, encoding="utf-8")
print("\nSaved to:", output_file)
print("Done.")
