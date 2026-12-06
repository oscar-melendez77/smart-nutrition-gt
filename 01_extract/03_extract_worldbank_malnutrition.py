"""
03_extract_worldbank_malnutrition.py
------------------------------------
WHAT THIS SCRIPT DOES
    Downloads child malnutrition, food-security and economic indicators for
    every Latin American country in config/latam_countries.csv (plus the
    "Latin America & Caribbean" regional average, code LCN) from the World
    Bank API, and saves them in:
        data/raw/worldbank_malnutrition_latam_raw.csv

    The World Bank collects these numbers from national health surveys
    (DHS, ENSMI...) and the UNICEF-WHO-World Bank Joint Malnutrition
    Estimates, so this one free source gives you comparable stunting numbers
    for the whole region.

    Money indicators are requested in current US$ (codes ending in .CD),
    because the whole project is shown in USD.

    No API key needed.

HOW TO RUN (from the project folder)
    python 01_extract/03_extract_worldbank_malnutrition.py
"""

import os
import time
import requests
import pandas as pd

print("=" * 60)
print("EXTRACT 3: Malnutrition indicators for Latin America (World Bank)")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Folders
# ---------------------------------------------------------------------------
script_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(script_folder)
raw_folder = os.path.join(project_folder, "data", "raw")
os.makedirs(raw_folder, exist_ok=True)
output_file = os.path.join(raw_folder, "worldbank_malnutrition_latam_raw.csv")

# ---------------------------------------------------------------------------
# STEP 2: Countries. The API accepts many codes joined with ";"
#         e.g. "ARG;BOL;BRA;...". LCN = Latin America & Caribbean average.
# ---------------------------------------------------------------------------
countries = pd.read_csv(os.path.join(project_folder, "config", "latam_countries.csv"))
country_codes = list(countries["iso3"]) + ["LCN"]
country_codes_text = ";".join(country_codes)
print("Countries requested:", country_codes_text)

# ---------------------------------------------------------------------------
# STEP 3: Indicators. Search for more codes at
#         https://data.worldbank.org/indicator
# ---------------------------------------------------------------------------
indicators = {
    "SH.STA.STNT.ZS": "Stunting, height for age (% of children under 5)",
    "SH.STA.WAST.ZS": "Wasting, weight for height (% of children under 5)",
    "SH.STA.MALN.ZS": "Underweight, weight for age (% of children under 5)",
    "SH.STA.OWGH.ZS": "Overweight, weight for height (% of children under 5)",
    "SN.ITK.DEFC.ZS": "Prevalence of undernourishment (% of population)",
    "SH.ANM.CHLD.ZS": "Anemia in children 6-59 months (%)",
    "NY.GDP.PCAP.CD": "GDP per capita (current US$)",
    "SI.POV.DDAY": "Poverty headcount at the international poverty line (% of population)",
    "SP.POP.TOTL": "Population, total",
}

# ---------------------------------------------------------------------------
# STEP 4: Download each indicator for all countries at once
# ---------------------------------------------------------------------------
all_rows = []

for indicator_code in indicators:
    print("\nDownloading", indicator_code, "-", indicators[indicator_code])

    url = (
        "https://api.worldbank.org/v2/country/"
        + country_codes_text
        + "/indicator/"
        + indicator_code
    )

    # The answer can come in several "pages". We start at page 1 and keep
    # asking for the next page until we have them all.
    page = 1
    total_pages = 1
    while page <= total_pages:
        params = {"format": "json", "per_page": 5000, "page": page}
        response = requests.get(url, params=params, timeout=60)
        response.raise_for_status()
        answer = response.json()

        # The answer is a list with 2 parts: [page_info, data_points].
        # If the indicator code is wrong, there is no 2nd part.
        if len(answer) < 2 or answer[1] is None:
            print("   No data returned (check the indicator code). Skipping.")
            break

        page_info = answer[0]
        data_points = answer[1]
        total_pages = page_info["pages"]

        for point in data_points:
            # Many years are empty (value = None): surveys are not yearly.
            # We keep them in the RAW file; we'll filter in transform.
            all_rows.append({
                "iso3": point["countryiso3code"],
                "country": point["country"]["value"],
                "indicator_code": point["indicator"]["id"],
                "indicator_name": point["indicator"]["value"],
                "year": point["date"],
                "value": point["value"],
            })

        print("   page", page, "of", total_pages, "-", len(data_points), "rows")
        page = page + 1

    time.sleep(0.5)

# ---------------------------------------------------------------------------
# STEP 5: Table and a quick check
# ---------------------------------------------------------------------------
malnutrition = pd.DataFrame(all_rows)
print("\nTotal rows:", len(malnutrition))

# Latest stunting value per country (a nice first look at the story)
stunting = malnutrition[
    (malnutrition["indicator_code"] == "SH.STA.STNT.ZS")
    & (malnutrition["value"].notna())
]
latest_stunting = stunting.sort_values("year").groupby("country").tail(1)
latest_stunting = latest_stunting.sort_values("value", ascending=False)
print("\nLatest stunting % per country (highest first):")
print(latest_stunting[["country", "year", "value"]].to_string(index=False))

# ---------------------------------------------------------------------------
# STEP 6: Save
# ---------------------------------------------------------------------------
malnutrition.to_csv(output_file, index=False, encoding="utf-8")
print("\nSaved", len(malnutrition), "rows to:", output_file)
print("Done.")
