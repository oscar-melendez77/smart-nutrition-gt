-- ---------------------------------------------------------------------------
-- faostat_food_supply
-- One row per country + food item + year: food available per person.
-- method tells you if the year uses the old (<=2009) or new (2010+) method.
-- ---------------------------------------------------------------------------
select
    iso3,
    country,
    item_code,
    item,
    year,
    method,
    sum(if(measure = 'fat_g_per_capita_day', value, null))     as fat_g_per_capita_day,
    sum(if(measure = 'food_kg_per_capita_year', value, null))  as food_kg_per_capita_year,
    sum(if(measure = 'kcal_per_capita_day', value, null))      as kcal_per_capita_day,
    sum(if(measure = 'protein_g_per_capita_day', value, null)) as protein_g_per_capita_day
from {{ ref('stg_faostat_food_balance') }}
group by iso3, country, item_code, item, year, method
order by iso3, item, year
