-- ---------------------------------------------------------------------------
-- int_exchange_rates_yearly
-- One row per country + year with both measures side by side ("pivot").
--   lcu_per_usd = how many units of local currency buy 1 US dollar
--   To convert:  usd = local_value / lcu_per_usd
-- fx_usable = false for countries whose official rate we don't trust
-- (Cuba 1974, Venezuela 2017: see var unreliable_fx_countries).
-- ---------------------------------------------------------------------------
with pivoted as (

    select
        iso3,
        country,
        year,
        -- if(condition, value, null): only rows of that measure count in the average
        avg(if(measure = 'lcu_per_usd', value, null))          as lcu_per_usd,
        avg(if(measure = 'ppp_lcu_per_intl_usd', value, null)) as ppp_lcu_per_intl_usd
    from {{ ref('stg_exchange_rates') }}
    group by iso3, country, year

)

select
    *,
    (
        lcu_per_usd is not null
        and iso3 not in (
            {%- for iso3 in var('unreliable_fx_countries') %}'{{ iso3 }}'{% if not loop.last %}, {% endif %}{% endfor -%}
        )
    ) as fx_usable
from pivoted
