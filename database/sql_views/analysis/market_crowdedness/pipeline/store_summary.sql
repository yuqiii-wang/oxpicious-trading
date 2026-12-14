-- The end-of-run store summary's CHEAP read (2026-12-09 slow-SQL audit,
-- monitor.sql_audit f069fe5f / d0a28d17): the former log-only censuses
-- GROUP BY'd/averaged the whole 5.4M-row market_crowdedness_year
-- (24.5s/run — a full Sort) and the hot-tech store (5.7s/run) every run
-- just to LOG counts the run's own [mc4/5] write lines already carry.
-- COUNT(*) rides the per-partition date indexes (parallel index-only
-- scans — 0.5s / 0.4s measured vs 30s) and MAX(date) is the index-edge
-- frontier; the per-code / per-year / avg-max detail is dropped. No args.
SELECT
    'year'::text AS store,
    (SELECT COUNT(*) FROM analysis.market_crowdedness_year) AS n_rows,
    (SELECT max(date) FROM analysis.market_crowdedness_year) AS last_date
UNION ALL
SELECT
    'hot_tech'::text AS store,
    (SELECT COUNT(*) FROM analysis.market_crowdedness_hot_tech) AS n_rows,
    (SELECT max(date) FROM analysis.market_crowdedness_hot_tech) AS last_date
