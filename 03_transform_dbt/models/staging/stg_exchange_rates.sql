-- ---------------------------------------------------------------------------
-- stg_exchange_rates
-- One row per country + year + measure, with real number types.
--   measure = lcu_per_usd (local currency per 1 USD)
--          or ppp_lcu_per_intl_usd (purchasing power parity)
-- (BigQuery types: INT64 = whole number, FLOAT64 = decimal number)
-- ---------------------------------------------------------------------------
select
    iso3,
    country,
    indicator_code,
    measure,
    cast(year as int64)     as year,
    cast(value as float64)  as value
from {{ source('raw', 'exchange_rates') }}
where value is not null
