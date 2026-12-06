-- ---------------------------------------------------------------------------
-- worldbank_latest
-- Surveys happen in different years in each country (Guatemala 2021,
-- Venezuela 2009...), so "compare countries" charts use the LATEST value per
-- country + indicator, and show its year.
--   data_age_years = this year - latest_year
--   is_stale       = older than var stale_after_years (5)
-- ---------------------------------------------------------------------------
with ranked as (

    select
        *,
        row_number() over (partition by iso3, indicator order by year desc) as recency_rank
    from {{ ref('stg_worldbank_indicators') }}

)

select
    iso3,
    country,
    indicator,
    indicator_name,
    year                                     as latest_year,
    value,
    extract(year from current_date()) - year as data_age_years,
    extract(year from current_date()) - year > {{ var('stale_after_years') }} as is_stale
from ranked
where recency_rank = 1
order by indicator, iso3
