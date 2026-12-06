-- ---------------------------------------------------------------------------
-- wfp_unmapped_commodities
-- WFP foods with no USDA match, most rows first. Add a rule for the important
-- ones in config/commodity_mapping.csv (and the food in config/usda_foods.csv
-- if it's new), then run  dbt build  again.
-- ---------------------------------------------------------------------------
select
    commodity,
    count(*) as `rows`      -- `backticks`: ROWS is a reserved word in BigQuery
from {{ ref('int_wfp_prices_per_kg') }}
where usda_food is null
  and not is_outlier
group by commodity
order by `rows` desc
