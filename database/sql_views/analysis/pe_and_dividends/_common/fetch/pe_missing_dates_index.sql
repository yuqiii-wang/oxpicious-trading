-- pe stage per-key missing-date probe — INDEX leg (analysis.pe_and_dividends).
--
-- Same contract as pe_missing_dates_stock (the per-key complement of
-- date-grain detection — see that file's banner), over the index
-- source pair: close from stats.index_basic_stats, pe from
-- stats.index_valuation (the weekly CSIndex peg merge). The stage's
-- weekly gate (fetch.pe_stage_due) still decides WHETHER the stage
-- runs; this probe only names the target dates once it does.
-- args:
--   cutoff: value date — active-universe window start (the SAME
--           recent-trading-day cutoff fetch_active_codes uses)
SELECT b.date,
       count(*) AS n_missing
FROM stats.index_basic_stats b
JOIN stats.index_valuation v ON v.date = b.date AND v.code = b.code
WHERE b.close IS NOT NULL
  AND v.pe > 0
  AND b.code IN (
      SELECT i.code FROM stats.index_identity i WHERE i.date >= {{cutoff}})
  AND NOT EXISTS (
      SELECT 1
      FROM analysis.pe p
      WHERE p.code = b.code
        AND p.sec_type = 1
        AND p.date = b.date)
GROUP BY b.date
ORDER BY b.date
