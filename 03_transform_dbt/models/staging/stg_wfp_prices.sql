-- ---------------------------------------------------------------------------
-- stg_wfp_prices
-- One row per market price, with proper types and cleaned text columns.
-- No business rules yet (that happens in the intermediate models).
-- safe_cast = cast, but a value that can't be converted becomes NULL
-- instead of failing the whole model.
-- ---------------------------------------------------------------------------
select
    iso3,
    country,
    safe_cast(date as date)                      as price_date,
    admin1,
    admin2,
    market,
    market_id,
    category,
    commodity,                                   -- original name, e.g. "Maize (white)"
    lower(trim(commodity))                       as commodity_clean,
    trim(unit)                                   as unit,
    lower(trim(pricetype))                       as pricetype,
    priceflag,
    upper(trim(currency))                        as currency,
    safe_cast(price as float64)                  as price_local,
    safe_cast(usdprice as float64)               as price_usd_wfp
from {{ source('raw', 'wfp_prices') }}
