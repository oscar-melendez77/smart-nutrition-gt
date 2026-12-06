-- ---------------------------------------------------------------------------
-- country_overview   (dashboard: 1 row per country)
-- Stunting (and its year), GDP per capita in USD, kcal supply, the best value
-- food and its smart score. has_price_data = false for countries without WFP
-- prices (Brazil, Chile, Cuba, Uruguay): show them as "no price data".
-- price_type = 'wholesale' for countries scored with wholesale prices
-- (Honduras, Colombia, Costa Rica, Paraguay): mark them on the dashboard.
-- ---------------------------------------------------------------------------
with stunting as (

    select iso3, country, value as stunting_pct, latest_year as stunting_year, is_stale as stunting_is_stale
    from {{ ref('worldbank_latest') }}
    where indicator = 'stunting_pct'

),

gdp as (

    select iso3, value as gdp_per_capita_usd, latest_year as gdp_year
    from {{ ref('worldbank_latest') }}
    where indicator = 'gdp_per_capita_usd'

),

kcal as (

    select iso3, year as kcal_year, kcal_per_capita_day, protein_g_per_capita_day
    from {{ ref('faostat_country_totals') }}
    where true      -- BigQuery wants a WHERE (or GROUP BY) next to QUALIFY
    qualify row_number() over (partition by iso3 order by year desc) = 1

),

best_food as (

    select iso3, commodity as best_value_food, smart_score as best_smart_score,
           usd_per_1000_kcal as best_usd_per_1000_kcal, last_month as price_last_month,
           price_type
    from {{ ref('smart_score_latest') }}
    where rank_in_country = 1
    qualify row_number() over (partition by iso3 order by smart_score desc) = 1

)

select
    s.iso3, s.country, s.stunting_pct, s.stunting_year, s.stunting_is_stale,
    g.gdp_per_capita_usd, g.gdp_year,
    k.kcal_per_capita_day, k.protein_g_per_capita_day, k.kcal_year,
    b.best_value_food, b.best_smart_score, b.best_usd_per_1000_kcal, b.price_last_month,
    b.price_type,
    (b.iso3 is not null) as has_price_data
from stunting s
left join gdp g       using (iso3)
left join kcal k      using (iso3)
left join best_food b using (iso3)
order by s.stunting_pct desc
