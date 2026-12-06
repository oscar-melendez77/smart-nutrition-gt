-- ---------------------------------------------------------------------------
-- wfp_unknown_units
-- Retail price rows dropped because their unit can't be turned into kg
-- (e.g. "Marmite", "Box"). Add the word to kg_per_word in
-- int_wfp_prices_per_kg.sql if one of them matters.
-- ---------------------------------------------------------------------------
select
    unit,
    commodity,
    count(*) as `rows`      -- `backticks`: ROWS is a reserved word in BigQuery
from {{ ref('int_wfp_prices_usd') }}
where unit not in (
    select distinct unit from {{ ref('int_wfp_prices_per_kg') }}
)
   or unit is null
group by unit, commodity
order by `rows` desc
