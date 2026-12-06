-- Guatemala's foods ranked by smart score (the featured story)
select *
from {{ ref('smart_score_latest') }}
where iso3 = 'GTM'
order by rank_in_country
