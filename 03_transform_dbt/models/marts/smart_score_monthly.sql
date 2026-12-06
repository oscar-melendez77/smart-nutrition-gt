-- ---------------------------------------------------------------------------
-- smart_score_monthly
-- THE HEART OF THE PROJECT: "How much nutrition does 1 US dollar buy?"
-- for every country + food + month.
--
--   nutrient per kg  = nutrient per 100 g x 10
--   nutrient per USD = nutrient per kg / USD per kg (median market price)
--   share of daily need per USD = nutrient per USD / adult daily need
--   SMART SCORE = average of the daily-need shares for kcal, protein, iron
--
-- Example: 1 USD buys 4,000 kcal of maize -> 4000 / 2000 = 2.0 days of energy.
-- Daily needs are vars in dbt_project.yml.
-- ---------------------------------------------------------------------------
with prices as (

    select *, usd_per_kg_median as usd_per_kg     -- median: less affected by one odd market
    from {{ ref('wfp_prices_monthly') }}
    where usda_food is not null

),

joined as (

    select
        prices.*,
        n.kcal, n.protein_g, n.iron_mg, n.zinc_mg, n.vitamin_a_ug
    from prices
    inner join {{ ref('usda_nutrients_per_100g') }} as n
        on prices.usda_food = n.food

),

per_usd as (

    select
        *,
        kcal         * 10 / usd_per_kg as kcal_per_usd,
        protein_g    * 10 / usd_per_kg as protein_g_per_usd,
        iron_mg      * 10 / usd_per_kg as iron_mg_per_usd,
        zinc_mg      * 10 / usd_per_kg as zinc_mg_per_usd,
        vitamin_a_ug * 10 / usd_per_kg as vitamin_a_ug_per_usd
    from joined

),

shares as (

    select
        *,
        kcal_per_usd         / {{ var('daily_kcal') }}         as kcal_daily_needs_per_usd,
        protein_g_per_usd    / {{ var('daily_protein_g') }}    as protein_g_daily_needs_per_usd,
        iron_mg_per_usd      / {{ var('daily_iron_mg') }}      as iron_mg_daily_needs_per_usd,
        zinc_mg_per_usd      / {{ var('daily_zinc_mg') }}      as zinc_mg_daily_needs_per_usd,
        vitamin_a_ug_per_usd / {{ var('daily_vitamin_a_ug') }} as vitamin_a_ug_daily_needs_per_usd,
        1000 / kcal_per_usd                                    as usd_per_1000_kcal   -- cost of 1,000 calories
    from per_usd

),

scored as (

    select
        *,
        -- Average of the 3 shares that are NOT missing, like pandas mean():
        -- add up the values (missing = 0), divide by how many are present.
        (
            coalesce(kcal_daily_needs_per_usd, 0)
          + coalesce(protein_g_daily_needs_per_usd, 0)
          + coalesce(iron_mg_daily_needs_per_usd, 0)
        ) / nullif(
            if(kcal_daily_needs_per_usd is null, 0, 1)
          + if(protein_g_daily_needs_per_usd is null, 0, 1)
          + if(iron_mg_daily_needs_per_usd is null, 0, 1),
            0
        ) as smart_score
    from shares

)

select
    *,
    -- 1 = best value food in that country that month
    rank() over (partition by iso3, month order by smart_score desc) as rank_in_country_month
from scored
order by iso3, month, rank_in_country_month
