-- ---------------------------------------------------------------------------
-- stg_worldbank_indicators
-- One row per country + indicator + year that HAS a value.
-- Gives each World Bank indicator code a short readable name.
-- LCN = "Latin America & Caribbean" average, kept as a benchmark.
-- ---------------------------------------------------------------------------
select
    -- the API sometimes returns an empty iso3 for regions, so we fix it
    case when country = 'Latin America & Caribbean' then 'LCN' else iso3 end as iso3,
    country,
    indicator_code,
    indicator_name,
    case indicator_code
        when 'SH.STA.STNT.ZS' then 'stunting_pct'
        when 'SH.STA.WAST.ZS' then 'wasting_pct'
        when 'SH.STA.MALN.ZS' then 'underweight_pct'
        when 'SH.STA.OWGH.ZS' then 'overweight_pct'
        when 'SN.ITK.DEFC.ZS' then 'undernourishment_pct'
        when 'SH.ANM.CHLD.ZS' then 'child_anemia_pct'
        when 'NY.GDP.PCAP.CD' then 'gdp_per_capita_usd'
        when 'SI.POV.DDAY'    then 'extreme_poverty_pct'
        when 'SP.POP.TOTL'    then 'population'
    end                         as indicator,
    cast(year as int64)         as year,
    cast(value as float64)      as value
from {{ source('raw', 'worldbank_malnutrition') }}
where value is not null
  and indicator_code in (
      'SH.STA.STNT.ZS', 'SH.STA.WAST.ZS', 'SH.STA.MALN.ZS', 'SH.STA.OWGH.ZS',
      'SN.ITK.DEFC.ZS', 'SH.ANM.CHLD.ZS', 'NY.GDP.PCAP.CD', 'SI.POV.DDAY', 'SP.POP.TOTL'
  )
