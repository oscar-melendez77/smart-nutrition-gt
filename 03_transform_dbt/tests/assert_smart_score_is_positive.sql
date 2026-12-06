-- A "singular" test: dbt fails the test if this query returns any rows.
-- Every smart score must be above zero (a zero or negative price is a bug).
select *
from {{ ref('smart_score_monthly') }}
where smart_score <= 0
