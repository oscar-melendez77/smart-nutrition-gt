-- ---------------------------------------------------------------------------
-- faostat_country_totals
-- The item "Grand Total" = the whole diet, per country and year.
-- ---------------------------------------------------------------------------
select
    iso3,
    country,
    year,
    method,
    fat_g_per_capita_day,
    food_kg_per_capita_year,
    kcal_per_capita_day,
    protein_g_per_capita_day
from {{ ref('faostat_food_supply') }}
where item = 'Grand Total'
order by iso3, year
