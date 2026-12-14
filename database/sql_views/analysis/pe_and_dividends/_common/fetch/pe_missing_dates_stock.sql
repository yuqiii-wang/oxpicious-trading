-- pe stage per-key missing-date probe — STOCK leg (analysis.pe_and_dividends).
--
-- The pe stage's incremental detection is PER KEY, not per date: a date
-- that already holds SOME analysis.pe rows (written while its source
-- basic-stats date was still partial) is never a "missing date" under
-- date-grain detection, so the absent keys stay missing forever
-- (2026-12-07, caution 19708: 2026-11-25 / 11-26 / 11-30 carried 1,480
-- of 3,593 stock PEs). This probe asks the complementary question —
-- which dates carry (code, date) keys the stage's fetch WOULD write
-- (active code, close non-null, source pe strictly positive — the
-- compute's own invalid-value rule) that analysis.pe does NOT hold?
-- Those dates become the stage's target dates; the incremental upsert
-- fills exactly the missing keys (and harmlessly re-writes the present
-- ones — conflict-overwrite is idempotent).
-- args:
--   cutoff: value date — active-universe window start (the SAME
--           recent-trading-day cutoff fetch_active_codes uses)
SELECT s.date,
       count(*) AS n_missing
FROM stats.stock_basic_stats s
WHERE s.close IS NOT NULL
  AND s.pe > 0
  AND s.code IN (
      SELECT i.code FROM stats.stock_identity i WHERE i.date >= {{cutoff}})
  AND NOT EXISTS (
      SELECT 1
      FROM analysis.pe p
      WHERE p.code = s.code
        AND p.sec_type = 2
        AND p.date = s.date)
GROUP BY s.date
ORDER BY s.date
