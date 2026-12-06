"""
check_for_updates.py
--------------------
WHAT THIS SCRIPT DOES
    Asks ONE data source "do you have new data since last time?" without
    downloading the data itself. Dagster runs it every day, for each source,
    and only runs that source's extract + transform when the answer is yes.

    Each source tells us its "version" in a different way:
      wfp       -> HDX: date each country's price file was last modified
      faostat   -> FAO bulk ZIPs: "Last-Modified" date of the files
      worldbank -> World Bank API: "lastupdated" date of each indicator
      fx        -> World Bank API: "lastupdated" of the exchange-rate indicators
      usda      -> USDA: publication date of each pinned food (config/usda_foods.csv)

    The last version we processed is kept in:
        data/state/last_seen.json

HOW TO RUN (from the project folder)
    python 00_check/check_for_updates.py wfp          -> CHECK only
    python 00_check/check_for_updates.py wfp --save   -> SAVE the current
                                                         version as "processed"

    Exit codes (how the script tells Dagster the answer):
      0   -> new data (or first run): Dagster runs the extract, load and dbt
      99  -> nothing new: Dagster skips this source's extract
      1   -> error (e.g. website down): Dagster retries, then shows red

    "--save" is called by Dagster only AFTER dbt build worked, so if a
    run fails, tomorrow's check still sees the data as new and tries again.

    The CHECK also writes the version it saw to data/state/pending_<source>.txt.
    "--save" then saves THAT version without asking the website again, so
    (1) we save exactly the version we extracted, and (2) a busy website
    (e.g. USDA "429 Too Many Requests") can't make the save fail.

    To force a full refresh: delete data/state/last_seen.json
"""

import os
import sys
import json
import datetime
import requests
import pandas as pd

# ---------------------------------------------------------------------------
# STEP 1: Read the command-line arguments
#   sys.argv is the list of words typed after "python":
#   ["00_check/check_for_updates.py", "wfp", "--save"]
# ---------------------------------------------------------------------------
valid_sources = ["wfp", "faostat", "worldbank", "fx", "usda"]

if len(sys.argv) < 2 or sys.argv[1] not in valid_sources:
    print("Usage: python 00_check/check_for_updates.py <source> [--save]")
    print("Sources:", valid_sources)
    sys.exit(1)

source = sys.argv[1]
save_mode = "--save" in sys.argv

print("=" * 60)
print("UPDATE CHECK:", source, "| mode:", "SAVE" if save_mode else "CHECK")
print("=" * 60)

# ---------------------------------------------------------------------------
# STEP 2: Folders and the state file
# ---------------------------------------------------------------------------
script_folder = os.path.dirname(os.path.abspath(__file__))
project_folder = os.path.dirname(script_folder)
state_folder = os.path.join(project_folder, "data", "state")
os.makedirs(state_folder, exist_ok=True)
state_file = os.path.join(state_folder, "last_seen.json")

if os.path.exists(state_file):
    with open(state_file, "r", encoding="utf-8") as f:
        state = json.load(f)
else:
    state = {}

# The version the last CHECK saw (see "pending" above)
pending_file = os.path.join(state_folder, "pending_" + source + ".txt")

# ---------------------------------------------------------------------------
# STEP 2b: SAVE mode, and the check already told us the version:
#          save it and stop (no request to the website needed)
# ---------------------------------------------------------------------------
if save_mode and os.path.exists(pending_file):
    with open(pending_file, "r", encoding="utf-8") as f:
        pending_version = f.read()
    state[source] = {
        "version": pending_version,
        "saved_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    with open(state_file, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.remove(pending_file)
    print("Saved the version seen by the last check of", source, "to", state_file)
    sys.exit(0)

countries = pd.read_csv(os.path.join(project_folder, "config", "latam_countries.csv"))

# ---------------------------------------------------------------------------
# STEP 3: Ask the source for its current version.
#   At the end of this step, "current_version" is a short text that changes
#   whenever the source publishes new data.
# ---------------------------------------------------------------------------
version_parts = []   # pieces like "GTM=2026-11-30" that we join at the end

if source == "wfp":
    # One HDX request per country. We read the "last_modified" date of the
    # main price CSV (the same file 01_extract_wfp_prices.py downloads).
    for _, row in countries.iterrows():
        iso3 = row["iso3"]
        response = requests.get(
            "https://data.humdata.org/api/3/action/package_show",
            params={"id": row["hdx_wfp_dataset"]},
            headers={"User-Agent": "smart-nutrition-latam-student-project"},
            timeout=60,
        )
        if response.status_code != 200:
            continue   # this country has no WFP dataset on HDX
        for resource in response.json()["result"]["resources"]:
            name = resource.get("name", "").lower()
            url = resource.get("url", "").lower()
            if "quickcharts" in name or "qc_" in url:
                continue
            if ("wfp_food_prices_" + iso3.lower()) in url or name.endswith("food prices"):
                last_modified = resource.get("last_modified") or resource.get("metadata_modified") or "unknown"
                print("   ", iso3, "price file last modified:", last_modified)
                version_parts.append(iso3 + "=" + str(last_modified))
                break

elif source == "faostat":
    # A HEAD request asks the server ONLY for the file's details (date and
    # size), not the file itself, so it's instant even for a 60 MB ZIP.
    for zip_name in ["FoodBalanceSheets_E_All_Data_(Normalized).zip",
                     "FoodBalanceSheetsHistoric_E_All_Data_(Normalized).zip"]:
        url = "https://bulks-faostat.fao.org/production/" + zip_name
        response = requests.head(url, allow_redirects=True, timeout=60)
        response.raise_for_status()
        last_modified = response.headers.get("Last-Modified", "")
        size = response.headers.get("Content-Length", "")
        etag = response.headers.get("ETag", "")
        print("   ", zip_name, "| Last-Modified:", last_modified, "| size:", size)
        version_parts.append(zip_name + "=" + last_modified + "|" + size + "|" + etag)

elif source == "worldbank" or source == "fx":
    # The World Bank API says when each indicator was last updated.
    # We ask for just 1 data point (per_page=1): we only need that date.
    if source == "worldbank":
        indicator_codes = ["SH.STA.STNT.ZS", "SH.STA.WAST.ZS", "SH.STA.MALN.ZS", "SH.STA.OWGH.ZS",
                           "SN.ITK.DEFC.ZS", "SH.ANM.CHLD.ZS", "NY.GDP.PCAP.CD", "SI.POV.DDAY", "SP.POP.TOTL"]
    else:
        indicator_codes = ["PA.NUS.FCRF", "PA.NUS.PPP"]

    for code in indicator_codes:
        url = "https://api.worldbank.org/v2/country/GTM/indicator/" + code
        response = requests.get(url, params={"format": "json", "per_page": 1}, timeout=60)
        response.raise_for_status()
        page_info = response.json()[0]
        last_updated = page_info.get("lastupdated", "unknown")
        print("   ", code, "last updated:", last_updated)
        version_parts.append(code + "=" + str(last_updated))

elif source == "usda":
    # USDA gives a publication date for each food. We ask for our pinned
    # foods in groups of 20 (the API limit per request).
    api_key = os.environ.get("USDA_API_KEY") or "DEMO_KEY"
    foods_config = pd.read_csv(os.path.join(project_folder, "config", "usda_foods.csv"))
    fdc_ids = [int(x) for x in foods_config["fdc_id"].dropna()]

    for start in range(0, len(fdc_ids), 20):
        group = fdc_ids[start:start + 20]
        response = requests.get(
            "https://api.nal.usda.gov/fdc/v1/foods",
            params={"fdcIds": group, "format": "abridged", "api_key": api_key},
            timeout=60,
        )
        response.raise_for_status()
        for food in response.json():
            published = food.get("publicationDate") or food.get("modifiedDate") or "unknown"
            version_parts.append(str(food.get("fdcId")) + "=" + str(published))

    print("   foods checked:", len(version_parts))
    # Also count the foods in the config: adding a food = a change too
    version_parts.append("foods_in_config=" + str(len(foods_config)))

# Sort the pieces so the order of answers never matters, then join them
version_parts.sort()
current_version = " ; ".join(version_parts)

if current_version == "":
    print("ERROR: the source returned no version information.")
    sys.exit(1)

# ---------------------------------------------------------------------------
# STEP 4a: SAVE mode -> remember this version as processed, and stop
# ---------------------------------------------------------------------------
if save_mode:
    state[source] = {
        "version": current_version,
        "saved_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    with open(state_file, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    print("Saved current version of", source, "to", state_file)
    sys.exit(0)

# ---------------------------------------------------------------------------
# STEP 4b: CHECK mode -> remember what we saw (for --save), then compare
#          with the last processed version
# ---------------------------------------------------------------------------
with open(pending_file, "w", encoding="utf-8") as f:
    f.write(current_version)

previous = state.get(source)

if previous is None:
    print("RESULT: first run for", source, "-> run the pipeline")
    sys.exit(0)

if previous["version"] != current_version:
    print("RESULT: NEW DATA for", source, "(last processed", previous["saved_at"] + ") -> run the pipeline")
    sys.exit(0)

print("RESULT: nothing new for", source, "since", previous["saved_at"], "-> skip")
sys.exit(99)
