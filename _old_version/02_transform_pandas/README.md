# 02_transform

These scripts read `data/raw/`, clean and join the data, and write to `data/processed/`. Run them in order, because each one may use the result of the one before.

| Script | What it does | Output in `data/processed/` |
|---|---|---|
| `01_transform_exchange_rates.py` | One row per country and year with local currency per USD. Cuba and Venezuela are marked not usable. | `exchange_rates.csv` |
| `02_transform_wfp_prices.py` | Keeps retail prices, converts to **USD per kg**, matches each commodity to a USDA food, removes outliers, and averages per month | `wfp_prices_monthly.csv`, `wfp_unmapped_commodities.csv` |
| `03_transform_faostat.py` | Joins historic data (up to 2009) with new data (2010 on). Keeps kcal, protein, fat and kg per person. | `faostat_food_supply.csv`, `faostat_country_totals.csv` |
| `04_transform_worldbank.py` | One row per country and year, plus the latest value per country with `data_age_years` and `is_stale` | `worldbank_country_year.csv`, `worldbank_latest.csv` |
| `05_transform_usda_nutrients.py` | One row per food with kcal, protein, iron, zinc, vitamin A and more per 100 g | `usda_nutrients_per_100g.csv` |
| `06_build_smart_score.py` | Nutrition per USD and the smart score | `smart_score_monthly.csv`, `smart_score_latest.csv` |

## How the smart score works

For each country, food and month:

1. **Price**: median retail price in USD per kg.
2. **Nutrition per USD** = (nutrient per kg) / (USD per kg). For example, `kcal_per_usd` is how many calories 1 dollar buys.
3. **Share of daily needs per USD**: divide by an adult's daily need (2000 kcal, 50 g protein, 18 mg iron).
4. **Smart score** = the average of those three shares. A score of 2.0 means 1 USD covers about 2 days of those needs, on average.

You can change the daily needs, or which nutrients count, at the top of `06_build_smart_score.py`.

`usd_per_1000_kcal` (the cost of 1,000 calories) is also saved, because it's easy to explain on a dashboard.

## Matching WFP foods to USDA foods

`config/commodity_mapping.csv` has one rule per line. `pattern` is matched against the WFP commodity name in lowercase, and the **first rule that matches wins**. An empty `usda_food` means "ignore it" (for example, eggplant or fuel).

After each run, look at `wfp_unmapped_commodities.csv`. It lists the foods with no match, sorted by number of rows. Add a rule for the important ones, and add the food to `01_extract/04_extract_usda_nutrients.py` if it's new.

## Decisions to know about (found in the first real run, Dec 2026)

- **Cuba and Venezuela exchange rates** are stale (1974 and 2017), so they're marked `fx_usable = False`. Their prices use WFP's own `usdprice`, and rows without it are dropped.
- **FAOSTAT method change in 2010**: historic data is used only up to 2009. The `method` column lets charts mark the change.
- **Stunting years differ by country** (Venezuela 2009 to Ecuador 2024). Use `worldbank_latest.csv` and show the year, and `is_stale` flags data older than 5 years.
- **WFP coverage**: 16 of 20 countries have prices. Brazil, Chile, Cuba and Uruguay have none, so they have no smart score. The dashboard shows them as "no price data" (`has_price_data` in the DuckDB view).
- **Units**: pounds, quintales (100 lb), grams and so on are converted to kg. Litres count as about 1 kg. Eggs sold by unit or dozen use 50 g per egg. Units that can't be converted are printed and dropped.
- **Always join on `iso3`**, because country names differ between sources ("Venezuela, RB").
