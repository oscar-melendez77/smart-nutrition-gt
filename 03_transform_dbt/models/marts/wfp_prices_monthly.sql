-- ---------------------------------------------------------------------------
-- wfp_prices_monthly
-- Average price in USD per kg, per country + commodity + month.
-- price_type = 'retail', or 'wholesale' for countries with no retail prices.
-- The original commodity name is kept, so "Maize (white)" and
-- "Maize (yellow)" stay separate rows. usda_food is empty when unmatched.
-- ---------------------------------------------------------------------------
-- BigQuery has no median() for GROUP BY, so step 1 adds the median to every
-- row with a window function (percentile_cont = median), and step 2 groups.
with with_median as (

    select
        *,
        percentile_cont(usd_per_kg, 0.5) over (
            partition by iso3, country, commodity, usda_food, price_type, month
        ) as median_in_group
    from {{ ref('int_wfp_prices_per_kg') }}
    where not is_outlier

)

select
    iso3,
    country,
    commodity,
    usda_food,
    price_type,
    month,
    extract(year from month)          as year,
    avg(usd_per_kg)                   as usd_per_kg_mean,
    any_value(median_in_group)        as usd_per_kg_median,   -- the same on every row of the group
    count(distinct market)            as markets,
    count(*)                          as observations
from with_median
group by iso3, country, commodity, usda_food, price_type, month
order by iso3, commodity, month
