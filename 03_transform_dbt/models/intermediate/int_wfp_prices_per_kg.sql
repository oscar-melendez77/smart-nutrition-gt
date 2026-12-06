-- ---------------------------------------------------------------------------
-- int_wfp_prices_per_kg
-- 1) Converts every unit to kg, so all prices are "USD per kg"
--      "KG" -> 1   "46 KG" -> 46   "Pound" -> 0.4536   "500 G" -> 0.5
--      "L" -> 1 (1 litre ~ 1 kg)
--      eggs only: "Dozen" -> 12 x 50 g, "30 pcs" -> 30 x 50 g, "Unit" -> 50 g
--    Units we can't convert (Marmite, Box...) are dropped. See the mart
--    wfp_unknown_units for the list.
-- 2) Matches each WFP commodity to a USDA food with the rules in
--    config/commodity_mapping.csv: the matching rule with the LOWEST
--    priority number wins. An empty usda_food means "ignore it".
-- 3) Picks the price type per country AND MONTH: RETAIL when that month has
--    at least one usable retail FOOD price, otherwise WHOLESALE.
--      - Honduras, Costa Rica and Paraguay only have wholesale prices, and
--        Colombia's few retail rows are "per Month" (not convertible).
--      - Guatemala's retail food prices stop in Dec 2015 (after that WFP only
--        has retail FUEL), but wholesale prices go on until today.
--    Wholesale is cheaper than what families pay, so wholesale smart scores
--    are a bit higher than retail ones: price_type shows which one a row is.
--    (Set var wholesale_fallback: false to go back to retail only.)
-- 4) Marks outliers: more than 5x above or below the median price of the
--    same country + commodity (usually typos in the source). They're dropped.
-- ---------------------------------------------------------------------------
with prices as (

    select * from {{ ref('int_wfp_prices_usd') }}

),

-- kg in ONE unit word. Add a line here to support a new unit.
-- (BigQuery: a list of STRUCTs (small rows) turned into a table with UNNEST)
kg_per_word as (

    select * from unnest(array<struct<word string, kg float64>>[
        ('kg', 1.0), ('kilogram', 1.0), ('kilo', 1.0),
        ('g', 0.001), ('gr', 0.001), ('gram', 0.001), ('grams', 0.001),
        ('mt', 1000.0),                                  -- metric ton
        ('pound', 0.4536), ('pounds', 0.4536), ('lb', 0.4536), ('lbs', 0.4536), ('libra', 0.4536),
        ('ounce', 0.02835), ('oz', 0.02835),
        ('quintal', 45.36),                              -- Central America: 100 pounds
        ('arroba', 11.34),                               -- 25 pounds
        ('l', 1.0), ('litre', 1.0), ('liter', 1.0), ('ml', 0.001),
        ('gallon', 3.785)
    ])

),

-- Split each different unit text into a number and a word: "46 KG" -> 46, 'kg'
-- r'...' is a "raw string": the backslashes in the pattern stay as they are.
unit_parts as (

    select
        unit,
        coalesce(
            safe_cast(regexp_extract(replace(lower(unit), ',', '.'), r'^\s*([0-9]*\.?[0-9]+)') as float64),
            1.0
        ) as amount,
        trim(regexp_replace(replace(lower(unit), ',', '.'), r'^\s*[0-9]*\.?[0-9]+', '')) as word
    from (select distinct unit from prices)

),

unit_to_kg as (

    select
        unit_parts.unit,
        -- kg for any food (weight and volume units only)
        unit_parts.amount * kg_per_word.kg as kg_per_unit,
        -- kg for eggs (weights work too, plus counts of eggs)
        case
            when kg_per_word.kg is not null                then unit_parts.amount * kg_per_word.kg
            when unit_parts.word in ('dozen', 'dozens')    then unit_parts.amount * 12 * {{ var('egg_kg') }}
            when unit_parts.word in ('unit', 'units', 'pcs', 'pc', 'piece', 'pieces', 'unidad')
                                                           then unit_parts.amount * {{ var('egg_kg') }}
            when unit_parts.word in ('cubeta', 'tray')     then unit_parts.amount * 30 * {{ var('egg_kg') }}  -- 30 eggs
        end as egg_kg_per_unit
    from unit_parts
    left join kg_per_word on unit_parts.word = kg_per_word.word

),

-- Every commodity name tested against every rule; keep the first match.
commodities as (

    select distinct commodity_clean from prices

),

matching_rules as (

    select
        commodities.commodity_clean,
        rules.usda_food,
        rules.priority
    from commodities
    cross join {{ ref('commodity_mapping') }} as rules      -- every name x every rule
    where regexp_contains(commodities.commodity_clean, rules.pattern)
    qualify row_number() over (
        partition by commodities.commodity_clean
        order by rules.priority
    ) = 1                                                   -- lowest priority number wins

),

-- Names that match no rule are kept, with an empty usda_food
commodity_to_food as (

    select
        commodities.commodity_clean,
        matching_rules.usda_food
    from commodities
    left join matching_rules on commodities.commodity_clean = matching_rules.commodity_clean

),

per_kg as (

    select
        prices.*,
        regexp_contains(prices.commodity_clean, r'\beggs?\b') as is_egg,
        case
            when regexp_contains(prices.commodity_clean, r'\beggs?\b') then unit_to_kg.egg_kg_per_unit
            else unit_to_kg.kg_per_unit
        end as kg_per_unit,
        commodity_to_food.usda_food
    from prices
    left join unit_to_kg        on prices.unit = unit_to_kg.unit
    left join commodity_to_food on prices.commodity_clean = commodity_to_food.commodity_clean

),

converted as (

    select
        *,
        price_usd / kg_per_unit as usd_per_kg
    from per_kg
    where kg_per_unit > 0

),

-- Months where the country has at least one usable retail FOOD price
-- (matched to a USDA food, so fuel doesn't count)
retail_months as (

    select distinct iso3, month
    from converted
    where pricetype = 'retail'
      and usda_food is not null

),

chosen_price_type as (

    select
        converted.*,
        converted.pricetype as price_type
    from converted
    left join retail_months
        on converted.iso3 = retail_months.iso3
       and converted.month = retail_months.month
    where converted.pricetype = 'retail'
       or (
            converted.pricetype = 'wholesale'
            and retail_months.iso3 is null                  -- no retail food price that month
            and {{ var('wholesale_fallback') }}
       )

),

with_median as (

    select
        *,
        -- retail and wholesale prices are compared separately.
        -- percentile_cont(x, 0.5) = the median (BigQuery has no median())
        percentile_cont(usd_per_kg, 0.5) over (partition by iso3, commodity, price_type) as median_usd_per_kg_country_commodity
    from chosen_price_type

)

select
    *,
    (
        usd_per_kg > median_usd_per_kg_country_commodity * {{ var('outlier_factor') }}
        or usd_per_kg < median_usd_per_kg_country_commodity / {{ var('outlier_factor') }}
    ) as is_outlier
from with_median
