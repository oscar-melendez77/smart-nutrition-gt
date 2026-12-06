-- ---------------------------------------------------------------------------
-- int_wfp_prices_usd
-- Keeps RETAIL and WHOLESALE prices, drops forecasts, and gives every
-- row a price in US dollars. (Retail = what families pay. Wholesale is only
-- used for countries with no usable retail prices: see int_wfp_prices_per_kg.)
-- Every row gets its USD price from:
--   a) WFP's own usdprice           (best: WFP used that month's rate)
--   b) the currency is already USD  (the price itself)
--   c) local price / our yearly World Bank exchange rate (only if fx_usable)
-- Rows that still have no USD price are dropped. For Cuba and Venezuela this
-- means only rows with WFP's usdprice survive.
-- ---------------------------------------------------------------------------
with retail as (

    select
        *,
        extract(year from price_date)  as year,
        date_trunc(price_date, month)  as month   -- e.g. 2024-03-01
    from {{ ref('stg_wfp_prices') }}
    where pricetype in ('retail', 'wholesale')
      and lower(coalesce(priceflag, '')) not like '%forecast%'
      and price_date is not null

),

usable_fx as (

    select iso3, year, lcu_per_usd
    from {{ ref('int_exchange_rates_yearly') }}
    where fx_usable

),

with_usd as (

    select
        retail.*,
        usable_fx.lcu_per_usd,
        case
            when retail.price_usd_wfp is not null then retail.price_usd_wfp
            when retail.currency = 'USD'          then retail.price_local
            when usable_fx.lcu_per_usd is not null then retail.price_local / usable_fx.lcu_per_usd
        end as price_usd,
        case
            when retail.price_usd_wfp is not null then 'wfp'
            when retail.currency = 'USD'          then 'already_usd'
            when usable_fx.lcu_per_usd is not null then 'world_bank_fx'
        end as usd_source
    from retail
    left join usable_fx
        on retail.iso3 = usable_fx.iso3
       and retail.year = usable_fx.year

)

select *
from with_usd
where price_usd > 0
