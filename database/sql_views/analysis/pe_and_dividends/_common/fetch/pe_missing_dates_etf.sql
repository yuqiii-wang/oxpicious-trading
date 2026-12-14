-- pe stage per-key missing-date probe — ETF leg (analysis.pe_and_dividends).
--
-- Same contract as pe_missing_dates_stock (the per-key complement of
-- date-grain detection — see that file's banner): dates whose
-- (code, date) keys the etf fetch WOULD write (active code, close
-- non-null, pre-computed harmonic constituent pe strictly positive)
-- but analysis.pe does not hold. 2026-12-07, caution 19708: 2026-11-25 /
-- 11-26 / 11-30 carried 6 of ~600 ETF PEs. A date whose SOURCE pe is
-- still NULL everywhere (2026-12-03, caution 19710) yields no expected
-- keys here — that repair belongs to builds.etf recomputing the column,
-- not to this stage.
-- args:
--   cutoff: value date — active-universe window start (the SAME
--           recent-trading-day cutoff fetch_active_codes uses)
SELECT b.date,
       count(*) AS n_missing
FROM stats.etf_basic_stats b
WHERE b.close IS NOT NULL
  AND b.pe > 0
  AND b.code IN (
      SELECT i.code FROM stats.etf_identity i WHERE i.date >= {{cutoff}})
  AND NOT EXISTS (
      SELECT 1
      FROM analysis.pe p
      WHERE p.code = b.code
        AND p.sec_type = 0
        AND p.date = b.date)
GROUP BY b.date
ORDER BY b.date
