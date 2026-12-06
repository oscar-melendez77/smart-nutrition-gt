-- One row per country + year: local currency per USD, PPP, and fx_usable.
select *
from {{ ref('int_exchange_rates_yearly') }}
order by iso3, year
