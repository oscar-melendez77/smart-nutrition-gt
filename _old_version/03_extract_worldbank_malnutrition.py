"""
03_extract_worldbank_malnutrition.py
------------------------------------
WHAT THIS SCRIPT DOES
    Downloads child malnutrition and food-security indicators for Guatemala
    from the World Bank API and saves them in
    data/raw/worldbank_malnutrition_gtm_raw.csv

    The World Bank collects these numbers from DHS / ENSMI health surveys and
    the UNICEF-WHO-World Bank Joint Malnutrition Estimates, so this one free
    source gives you the "stunting story" without registering anywhere.

    No API key needed.

HOW TO RUN
    python 03_extract_worldbank_malnutrition.py
"""

import os
import requests
import pandas as pd

print("=" * 60)
print("STEP 3: Extract malnutrition indicators (source: World Bank)")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 1: Output folder
# ---------------------------------------------------------------------------
project_folder = os.path.dirname(os.path.abspath(__file__))
raw_folder = os.path.join(project_folder, "data", "raw")
os.makedirs(raw_folder, exist_ok=True)
output_file = os.path.join(raw_folder, "worldbank_malnutrition_gtm_raw.csv")

# ---------------------------------------------------------------------------
# STEP 2: Choose the country and the indicators we want
# ---------------------------------------------------------------------------
# GTM is Guatemala's 3-letter code. Add more codes (e.g. "HND;SLV;MEX")
# separated by ";" if you want to compare with neighbours later.
country_code = "GTM"

# Each indicator has a code. You can search for more codes at:
# https://data.worldbank.org/indicator
indicators = {
    "SH.STA.STNT.ZS": "Stunting, height for age (% of children under 5)",
    "SH.STA.WAST.ZS": "Wasting, weight for height (% of children under 5)",
    "SH.STA.MALN.ZS": "Underweight, weight for age (% of children under 5)",
    "SH.STA.OWGH.ZS": "Overweight, weight for height (% of children under 5)",
    "SN.ITK.DEFC.ZS": "Prevalence of undernourishment (% of population)",
    "SH.ANM.CHLD.ZS": "Anemia in children 6-59 months (%)",
    "NY.GDP.PCAP.CD": "GDP per capita (current US$)",
    "SI.POV.NAHC": "Poverty headcount at national poverty line (%)",
}

# ---------------------------------------------------------------------------
# STEP 3: Download each indicator, one at a time, and collect the rows
# ---------------------------------------------------------------------------
all_rows = []   # we will put every data point in this list

for indicator_code in indicators:
    print("\nDownloading", indicator_code, "-", indicators[indicator_code])

    url = (
        "https://api.worldbank.org/v2/country/"
        + country_code
        + "/indicator/"
        + indicator_code
    )
    # format=json -> answer in JSON;  per_page=1000 -> all years in one page
    response = requests.get(url, params={"format": "json", "per_page": 1000}, timeout=60)
    response.raise_for_status()
    answer = response.json()

    # The answer is a list with 2 parts: [page_info, data_points].
    # If the indicator code is wrong, there is no 2nd part.
    if len(answer) < 2 or answer[1] is None:
        print("   No data returned (check the indicator code). Skipping.")
        continue

    data_points = answer[1]
    years_with_value = 0

    for point in data_points:
        # Many years are empty (value = None) because surveys are not yearly.
        # We keep them anyway in the RAW file; we'll filter later.
        all_rows.append({
            "country_code": point["countryiso3code"],
            "country": point["country"]["value"],
            "indicator_code": point["indicator"]["id"],
            "indicator_name": point["indicator"]["value"],
            "year": point["date"],
            "value": point["value"],
        })
        if point["value"] is not None:
            years_with_value = years_with_value + 1

    print("   Years with a value:", years_with_value, "out of", len(data_points))

# ---------------------------------------------------------------------------
# STEP 4: Turn the list into a table and look at it
# ---------------------------------------------------------------------------
malnutrition = pd.DataFrame(all_rows)
print("\nTotal rows:", len(malnutrition))

# Show the most recent non-empty value of stunting, as a sanity check
stunting = malnutrition[
    (malnutrition["indicator_code"] == "SH.STA.STNT.ZS")
    & (malnutrition["value"].notna())
].sort_values("year")
print("\nStunting values found (year, %):")
print(stunting[["year", "value"]].to_string(index=False))

# ---------------------------------------------------------------------------
# STEP 5: Save
# ---------------------------------------------------------------------------
malnutrition.to_csv(output_file, index=False, encoding="utf-8")
print("\nSaved", len(malnutrition), "rows to:", output_file)
print("Done.")
