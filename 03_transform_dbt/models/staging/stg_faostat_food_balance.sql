-- ---------------------------------------------------------------------------
-- stg_faostat_food_balance
-- Joins the two FAOSTAT files into ONE time series:
--   historic file (old method): years up to 2009
--   new file (new method):      years from 2010 on
-- The "method" column says which one each row came from, so charts can mark
-- the change in 2010.
-- We keep only the 4 measures we need and give them short names.
-- (The load script renamed "Item Code" to item_code, "Year" to year, etc.)
-- ---------------------------------------------------------------------------
with both_files as (

    -- We list the columns by name, because the new file has an extra
    -- "note" column and UNION ALL needs the same columns on both sides.
    select iso3, area, item_code, item, year, element, value, 'historic (before 2010)' as method
    from {{ source('raw', 'faostat_fbs_historic') }}
    where cast(year as int64) <= 2009

    union all

    select iso3, area, item_code, item, year, element, value, 'new (2010 on)' as method
    from {{ source('raw', 'faostat_fbs') }}
    where cast(year as int64) >= 2010

)

select
    iso3,
    area                            as country,
    cast(item_code as int64)        as item_code,
    item,
    cast(year as int64)             as year,
    method,
    case element
        when 'Food supply (kcal/capita/day)'          then 'kcal_per_capita_day'
        when 'Protein supply quantity (g/capita/day)' then 'protein_g_per_capita_day'
        when 'Fat supply quantity (g/capita/day)'     then 'fat_g_per_capita_day'
        when 'Food supply quantity (kg/capita/yr)'    then 'food_kg_per_capita_year'
    end                             as measure,
    cast(value as float64)          as value
from both_files
where element in (
    'Food supply (kcal/capita/day)',
    'Protein supply quantity (g/capita/day)',
    'Fat supply quantity (g/capita/day)',
    'Food supply quantity (kg/capita/yr)'
)
