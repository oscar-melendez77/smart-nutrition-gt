-- ---------------------------------------------------------------------------
-- smart_score_latest
-- Average of the LAST 12 MONTHS with data, per country + food.
-- Each country's own last month is used (data ends at different dates).
-- One price type per country: retail if it has any recent retail prices,
-- otherwise wholesale.
-- ---------------------------------------------------------------------------
with with_last_month as (

    select
        *,
        max(month) over (partition by iso3) as last_month_country
    from {{ ref('smart_score_monthly') }}

),

last_12_months as (

    select *
    from with_last_month
    where month > date_sub(last_month_country, interval 12 month)

),

-- Retail first: if a country has ANY retail price in its last 12 months,
-- use only retail here. Wholesale is used only when there is no retail
-- (e.g. Guatemala since 2016, Honduras, Colombia...).
countries_with_recent_retail as (

    select distinct iso3
    from last_12_months
    where price_type = 'retail'

),

recent as (

    select last_12_months.*
    from last_12_months
    left join countries_with_recent_retail
        on last_12_months.iso3 = countries_with_recent_retail.iso3
    where last_12_months.price_type = 'retail'
       or countries_with_recent_retail.iso3 is null

),

averaged as (

    select
        iso3,
        country,
        commodity,
        usda_food,
        price_type,
        max(month)               as last_month,
        count(distinct month)    as months_of_data,
        avg(usd_per_kg)          as usd_per_kg,
        avg(kcal_per_usd)        as kcal_per_usd,
        avg(protein_g_per_usd)   as protein_g_per_usd,
        avg(iron_mg_per_usd)     as iron_mg_per_usd,
        avg(usd_per_1000_kcal)   as usd_per_1000_kcal,
        avg(smart_score)         as smart_score
    from recent
    group by iso3, country, commodity, usda_food, price_type

)

select
    *,
    rank() over (partition by iso3 order by smart_score desc) as rank_in_country
from averaged
order by iso3, rank_in_country
