-- Stage completeness — builds/etf_tech: stats.etf_tech_stats (the
-- daily build's primary output) per ETF code vs that code's own bars
-- frontier. Zero rows = complete; one gap row (gap_code NOT NULL) per
-- lagging code: the build's per-code incremental plan fills a 1-day
-- stagger with the next pass, beyond that the nightly build stopped —
-- the analysis stage would run on panels missing the code's newest
-- session. Reference is the BARS table (stats.etf_basic_stats
-- close IS NOT NULL), never stats.etf_identity (the intraday stream
-- pollers pre-seed it during the live session — pre_check.py L32).
-- NAV-SYNTHESIZED bars are OUT of scope (2026-12-15): a feeder fund's
-- rows (is_ohl_estimated — builds.etf.feeder_nav writes etf_identity +
-- etf_basic_stats ONLY, no tech/adjustment/liquidity rows, by that
-- builder's contract) carry no tech expectation — counting them flagged
-- every feeder fund forever (the 14 standing gap rows were ALL
-- is_ohl_estimated codes; the 2026-12-09..14 nightly nags).
-- Served by server_cluster/maintainer/stage_completeness.py
-- (StageCompletenessReader — the StageGate data phase + GET /stage-
-- completeness).
-- args: none
WITH bars AS (
    SELECT b.code, MAX(b.date) AS frontier_date
    FROM stats.etf_basic_stats b
    WHERE b.close IS NOT NULL
      AND NOT COALESCE(b.is_ohl_estimated, FALSE)
    GROUP BY b.code
),
built AS (
    SELECT t.code, MAX(t.date) AS latest_date
    FROM stats.etf_tech_stats t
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
