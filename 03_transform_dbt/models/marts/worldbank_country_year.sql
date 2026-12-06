-- ---------------------------------------------------------------------------
-- worldbank_country_year
-- One row per country + year, one column per indicator.
-- ---------------------------------------------------------------------------
select
    iso3,
    country,
    year,
    avg(if(indicator = 'child_anemia_pct', value, null))     as child_anemia_pct,
    avg(if(indicator = 'extreme_poverty_pct', value, null))  as extreme_poverty_pct,
    avg(if(indicator = 'gdp_per_capita_usd', value, null))   as gdp_per_capita_usd,
    avg(if(indicator = 'overweight_pct', value, null))       as overweight_pct,
    avg(if(indicator = 'population', value, null))           as population,
    avg(if(indicator = 'stunting_pct', value, null))         as stunting_pct,
    avg(if(indicator = 'undernourishment_pct', value, null)) as undernourishment_pct,
    avg(if(indicator = 'underweight_pct', value, null))      as underweight_pct,
    avg(if(indicator = 'wasting_pct', value, null))          as wasting_pct
from {{ ref('stg_worldbank_indicators') }}
group by iso3, country, year
order by iso3, year
