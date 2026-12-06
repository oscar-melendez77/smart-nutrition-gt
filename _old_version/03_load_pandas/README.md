# 03_load

`01_load_duckdb.py` loads every CSV in `data/processed/` into **`data/warehouse/smart_nutrition.duckdb`**. Each CSV becomes a table with the same name, and tables are replaced on every run.

Views for the dashboard:
- **`v_country_overview`**: one row per country with stunting (and its year), GDP per capita in USD, kcal supply, the best value food and its smart score, and `has_price_data`.
- **`v_guatemala_story`**: Guatemala's foods ranked by smart score.

## Looking at the data
- **Python**:
  ```python
  import duckdb
  con = duckdb.connect("data/warehouse/smart_nutrition.duckdb")
  print(con.sql("SELECT * FROM v_country_overview").df())
  ```
- **DBeaver** (free SQL tool): New connection > DuckDB > pick the file.
- **Power BI**: there's no built-in DuckDB connector, so use the CSVs in `data/processed/` or the DuckDB ODBC driver.

Close other programs that have the file open before running the load, because DuckDB allows only one writer at a time.
