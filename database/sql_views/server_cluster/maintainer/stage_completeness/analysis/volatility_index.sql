-- Stage completeness — analysis/volatility_index: analysis.volatility
-- (sec_type = index) per index code vs that code's own bars frontier.
-- Zero rows = complete; one gap row (gap_code NOT NULL) per lagging
-- code. SCOPE: every index code the panel itself builds — the SAME
-- admission, read off the bars table here (no stored list). 1-day
-- slack for the staggered bar arrival (about 310 of 523 index codes
-- land their newest bar a day late; the panel's per-code incremental
-- plan fills it with the next pass), beyond that the nightly pass did
-- not extend the code — the strategy stage consumes the panel's
-- output. Mirrors daily_check/analysis/volatility.sql in the uniform
-- gap-row contract (gap_date / gap_code / detail).
-- Served by server_cluster/maintainer/stage_completeness.py
-- (StageCompletenessReader — the StageGate data phase + GET /stage-
-- completeness).
-- args: none
WITH frontier AS (
    SELECT b.code, MAX(b.date) AS frontier_date
    FROM stats.index_basic_stats b
    WHERE b.close IS NOT NULL
    GROUP BY b.code
),
built AS (
    SELECT code, MAX(date) AS latest_date
    FROM analysis.volatility
    WHERE sec_type = 1
    GROUP BY code
)
SELECT c.latest_date AS gap_date,
       f.code::text AS gap_code,
       'volatility frontier ' || COALESCE(c.latest_date::text, 'never')
         || ' behind bars ' || f.frontier_date::text AS detail
  FROM frontier f
  LEFT JOIN built c ON c.code = f.code
 WHERE c.latest_date IS NULL
    OR c.latest_date < f.frontier_date - INTERVAL '1 day'
