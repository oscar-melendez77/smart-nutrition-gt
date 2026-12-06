# 03_transform_dbt (the "T" in ELT)

A dbt project (adapter: **dbt-bigquery**) that turns the raw tables loaded by `02_load/` into clean tables for the dashboard. Everything is SQL, in BigQuery's dialect (GoogleSQL).

## How to run
From this folder (dbt reads `profiles.yml` from the folder you're in):

```powershell
cd "C:\Users\tony_\Documents\Smart Nutrition GT\03_transform_dbt"
$env:GCP_PROJECT_ID = "your-project-id"                 # once per PowerShell window
dbt build --profiles-dir .                                # seeds + all models + all tests
dbt build --profiles-dir . --select smart_score_monthly+  # one model and everything after it
dbt docs generate --profiles-dir .; dbt docs serve --profiles-dir .   # a website with every model and the lineage graph
```

The warehouse is **BigQuery**. `profiles.yml` takes the project from `GCP_PROJECT_ID`, the key from `GCP_KEYFILE` (default `../secrets/gcp-key.json`) and the location from `GCP_LOCATION` (default `us-central1`). Each "schema" below is a BigQuery **dataset**. Setup: `../GCP_SETUP.md`.

## Layers
| Schema | Folder | What happens there | Stored as |
|---|---|---|---|
| `raw` | (made by `02_load/`) | the CSVs as they are, all text, column names lowercase | tables |
| `config` | `../config/*.csv` (seeds) | countries, USDA foods, commodity mapping rules | tables |
| `staging` | `models/staging/` | one model per raw table: rename, cast types, keep the rows and measures we use | views |
| `intermediate` | `models/intermediate/` | the business rules: exchange rates, USD prices, kg units, commodity mapping, outliers | tables |
| `marts` | `models/marts/` | final tables for the dashboard | tables |

### Lineage
```
raw.exchange_rates ─ stg_exchange_rates ─ int_exchange_rates_yearly ─┬─ exchange_rates
raw.wfp_prices ───── stg_wfp_prices ──────────────── int_wfp_prices_usd ─ int_wfp_prices_per_kg ─┬─ wfp_prices_monthly ─┐
config.commodity_mapping ─────────────────────────────────────────────────────┘  ├─ wfp_unmapped_commodities
                                                                                    └─ wfp_unknown_units
raw.usda_nutrients ─ stg_usda_nutrients ─ usda_nutrients_per_100g ─────────────────────────────────┴─ smart_score_monthly ─ smart_score_latest ─┬─ guatemala_story
raw.faostat_fbs(+historic) ─ stg_faostat_food_balance ─ faostat_food_supply ─ faostat_country_totals ──────────────────────────┤
raw.worldbank_malnutrition ─ stg_worldbank_indicators ─ worldbank_latest / worldbank_country_year ────────────────────────────┴─ country_overview
```
(`dbt docs serve` draws this graph for you.)

## Marts (what the dashboard reads)
| Table | One row per | Notes |
|---|---|---|
| `marts.country_overview` | country | stunting + its year, GDP per capita in USD, kcal supply, best value food and its smart score, `has_price_data` |
| `marts.guatemala_story` | Guatemala food | ranked by smart score |
| `marts.smart_score_latest` | country + food | average of each country's last 12 months with data, ranked |
| `marts.smart_score_monthly` | country + food + month | nutrition per USD and the smart score |
| `marts.wfp_prices_monthly` | country + commodity + month | retail USD per kg (mean and median), markets, observations |
| `marts.wfp_unmapped_commodities` | commodity | foods with no USDA match. Add rules to the mapping. |
| `marts.wfp_unknown_units` | unit + commodity | units that can't be converted to kg (rows dropped) |
| `marts.faostat_food_supply` | country + item + year | kcal, protein, fat per person per day, kg per year, `method` |
| `marts.faostat_country_totals` | country + year | the whole diet ("Grand Total") |
| `marts.worldbank_country_year` | country + year | one column per indicator |
| `marts.worldbank_latest` | country + indicator | latest value, `latest_year`, `data_age_years`, `is_stale` |
| `marts.usda_nutrients_per_100g` | food | kcal, protein, iron, zinc, vitamin A... per 100 g |
| `marts.exchange_rates` | country + year | local currency per USD, `fx_usable` |

## How the smart score works
For each country, food and month (`models/marts/smart_score_monthly.sql`):

1. **Price**: median retail price in USD per kg.
2. **Nutrition per USD** = (nutrient per kg) / (USD per kg). For example, `kcal_per_usd` is how many calories 1 dollar buys.
3. **Share of daily needs per USD**: divide by an adult's daily need (2000 kcal, 50 g protein, 18 mg iron).
4. **Smart score** = the average of those three shares. A score of 2.0 means 1 USD covers about 2 days of those needs, on average.

The daily needs and other settings (outlier factor, egg weight, stale years, countries with unreliable exchange rates) are `vars` at the bottom of `dbt_project.yml`. Change one there, or for a single run: `dbt build --vars "{daily_iron_mg: 8}"`.

`usd_per_1000_kcal` (the cost of 1,000 calories) is also saved, because it's easy to explain on a dashboard.

## Matching WFP foods to USDA foods
`config/commodity_mapping.csv` has one rule per line: `priority,pattern,usda_food`. `pattern` is a regular expression matched against the WFP commodity name in lowercase, and **the matching rule with the lowest priority number wins**. An empty `usda_food` means "ignore it" (for example, eggplant or fuel).

After each run, look at `marts.wfp_unmapped_commodities`. Add a rule for the important ones (and the food to `config/usda_foods.csv` if it's new), then `dbt build` again.

## Tests
`dbt build` runs the tests in the `_*.yml` files (not null, unique, accepted values) and `tests/assert_smart_score_is_positive.sql`. If a test fails, the models after it are skipped, so bad data never reaches the marts.

## Decisions to know about (found in the first real run, Dec 2026)
- **Cuba and Venezuela exchange rates** are stale (1974 and 2017), so they're marked `fx_usable = false`. Their prices use WFP's own `usdprice`, and rows without it are dropped.
- **FAOSTAT method change in 2010**: historic data is used only up to 2009. The `method` column lets charts mark the change.
- **Stunting years differ by country** (Venezuela 2009 to Ecuador 2024). Use `worldbank_latest` and show the year, and `is_stale` flags data older than 5 years.
- **Retail first, wholesale as a fallback**: for each country and month, retail food prices are used when there are any, and wholesale prices otherwise. This matters for:
  - **Guatemala**: WFP's retail food prices stop in Dec 2015 (after that only fuel), but wholesale prices go on until today. Since 2016 its scores use wholesale (black beans, white and yellow maize, rice, potatoes).
  - **Honduras, Costa Rica, Paraguay**: only wholesale prices exist. **Colombia**: its few retail rows are "per Month" and can't be converted to kg.
  `smart_score_latest` uses one price type per country: retail if the country has any retail price in its last 12 months, otherwise wholesale. Wholesale is cheaper than what families pay, so wholesale scores run a bit high. `price_type` in `wfp_prices_monthly`, `smart_score_latest` and `country_overview` says which one was used, so mark it on the dashboard (and on Guatemala's time series, where it switches in 2016). Set the var `wholesale_fallback: false` to use retail only.
- **No WFP prices at all**: Brazil, Chile, Cuba and Uruguay have no smart score. `country_overview.has_price_data` is false for them, and the dashboard shows "no price data".
- **Fresh green or string beans** are ignored by the commodity mapping, because they aren't dry beans.
- **Units**: pounds, quintales (100 lb), grams, metric tons and so on are converted to kg. Litres count as about 1 kg. Eggs sold by unit or dozen use 50 g per egg. Units that can't be converted are listed in `marts.wfp_unknown_units` and dropped.
- **Always join on `iso3`**, because country names differ between sources ("Venezuela, RB").

## Looking at the data
- **BigQuery console**: https://console.cloud.google.com/bigquery, pick your project, then run `SELECT * FROM marts.country_overview`.
- **Python**:
  ```python
  from google.cloud import bigquery
  client = bigquery.Client.from_service_account_json("secrets/gcp-key.json")
  print(client.query("SELECT * FROM marts.country_overview").to_dataframe())
  ```
- **Looker Studio** (free) or **Power BI**: both have a built-in BigQuery connector. Point them at the `marts` dataset.
