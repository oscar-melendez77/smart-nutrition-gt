-- ---------------------------------------------------------------------------
-- usda_nutrients_per_100g
-- One row per food, one column per nutrient, all per 100 g of food as sold.
-- ---------------------------------------------------------------------------
select
    food,
    fdc_id,
    usda_description,
    max(if(nutrient = 'calcium_mg', value_per_100g, null))   as calcium_mg,
    max(if(nutrient = 'carbs_g', value_per_100g, null))      as carbs_g,
    max(if(nutrient = 'fat_g', value_per_100g, null))        as fat_g,
    max(if(nutrient = 'fiber_g', value_per_100g, null))      as fiber_g,
    max(if(nutrient = 'folate_ug', value_per_100g, null))    as folate_ug,
    max(if(nutrient = 'iron_mg', value_per_100g, null))      as iron_mg,
    max(if(nutrient = 'kcal', value_per_100g, null))         as kcal,
    max(if(nutrient = 'protein_g', value_per_100g, null))    as protein_g,
    max(if(nutrient = 'vitamin_a_ug', value_per_100g, null)) as vitamin_a_ug,
    max(if(nutrient = 'vitamin_c_mg', value_per_100g, null)) as vitamin_c_mg,
    max(if(nutrient = 'zinc_mg', value_per_100g, null))      as zinc_mg
from {{ ref('stg_usda_nutrients') }}
group by food, fdc_id, usda_description
order by food
