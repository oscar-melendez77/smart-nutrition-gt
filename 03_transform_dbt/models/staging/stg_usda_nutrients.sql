-- ---------------------------------------------------------------------------
-- stg_usda_nutrients
-- One row per food + nutrient, only the nutrients we use, with a short name.
-- Energy appears twice in USDA (KCAL and kJ); we keep only KCAL.
-- ---------------------------------------------------------------------------
with labelled as (

    select
        food,
        cast(fdc_id as int64)            as fdc_id,
        usda_description,
        nutrient_name,
        upper(unit)                      as unit,
        cast(value_per_100g as float64)  as value_per_100g,
        case
            when nutrient_name = 'Energy'                          and upper(unit) = 'KCAL' then 'kcal'
            when nutrient_name = 'Protein'                         and upper(unit) = 'G'    then 'protein_g'
            when nutrient_name = 'Total lipid (fat)'               and upper(unit) = 'G'    then 'fat_g'
            when nutrient_name = 'Carbohydrate, by difference'     and upper(unit) = 'G'    then 'carbs_g'
            when nutrient_name = 'Fiber, total dietary'            and upper(unit) = 'G'    then 'fiber_g'
            when nutrient_name = 'Iron, Fe'                        and upper(unit) = 'MG'   then 'iron_mg'
            when nutrient_name = 'Zinc, Zn'                        and upper(unit) = 'MG'   then 'zinc_mg'
            when nutrient_name = 'Calcium, Ca'                     and upper(unit) = 'MG'   then 'calcium_mg'
            when nutrient_name = 'Vitamin A, RAE'                  and upper(unit) = 'UG'   then 'vitamin_a_ug'
            when nutrient_name = 'Vitamin C, total ascorbic acid'  and upper(unit) = 'MG'   then 'vitamin_c_mg'
            when nutrient_name = 'Folate, total'                   and upper(unit) = 'UG'   then 'folate_ug'
        end                              as nutrient
    from {{ source('raw', 'usda_nutrients') }}

)

select *
from labelled
where nutrient is not null
