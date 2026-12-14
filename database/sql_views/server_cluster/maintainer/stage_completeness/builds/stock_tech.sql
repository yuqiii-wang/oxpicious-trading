-- Stage completeness — builds/stock_tech: stats.stock_tech_stats (the
-- daily build's primary output) per stock code vs that code's own bars
-- frontier. Zero rows = complete; one gap row (gap_code NOT NULL) per
-- lagging code: the build's per-code incremental plan fills a 1-day
-- stagger with the next pass, beyond that the nightly build stopped —
-- the analysis stage would run on panels missing the code's newest
-- session.
-- SCOPE: the IMPORTANT stocks only (the compute scope, user-directed
-- 2026-12-06 "only important stocks are used for computation") — the
-- scope mirror reads stats.sec_importance_ranks here at check time
-- (importance_rank <= 1), never a stored list. Reference is the BARS
-- table (stats.stock_basic_stats close IS NOT NULL), never
-- stats.stock_identity (the intraday stream pollers pre-seed it during
-- the live session — pre_check.py L32).
-- Served by server_cluster/maintainer/stage_completeness.py
-- (StageCompletenessReader — the StageGate data phase + GET /stage-
-- completeness).
-- args: none
WITH bars AS (
    SELECT b.code, MAX(b.date) AS frontier_date
    FROM stats.stock_basic_stats b
    JOIN stats.sec_importance_ranks r
      ON r.code = b.code AND r.sec_type = 2 AND r.importance_rank <= 1
    WHERE b.close IS NOT NULL
    GROUP BY b.code
),
built AS (
    SELECT t.code, MAX(t.date) AS latest_date
    FROM stats.stock_tech_stats t
    GROUP BY t.code
)
SELECT c.latest_date AS gap_date,
       f.code::text AS gap_code,
       'tech frontier ' || COALESCE(c.latest_date::text, 'never')
         || ' behind bars ' || f.frontier_date::text AS detail
  FROM bars f
  LEFT JOIN built c ON c.code = f.code
 WHERE c.latest_date IS NULL
    OR c.latest_date < f.frontier_date - INTERVAL '1 day'
