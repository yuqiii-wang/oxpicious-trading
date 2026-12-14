-- pe_ratio step (analysis.pe_and_dividends, pe/ratio.py) — the parent
-- run's PENDING probe: does the sec_type have any (code, date) ratio key
-- missing inside the recent trading window? Scoped to the window (not
-- the whole history) so rows below the cutoff never re-flag — a delisted
-- code's historical pe rows would otherwise keep the sec_type pending
-- (and the full processor re-running) forever. Missing keys below the
-- cutoff still converge: whenever the pe stage next processes the
-- sec_type, the step's own detection fills EVERY missing key of the
-- frame's codes.
-- args:
--   sec_type: value int — the scope's sec_type label code
--   cutoff: value date — recent_trading_day_cutoff(RECENT_TRADING_DAYS),
--     the active-universe pre-filter's own cutoff
--   bench_sec_type: value int — the benchmark's sec_type label code
--   bench_code: value text — the benchmark code
SELECT EXISTS (
    SELECT 1
    FROM analysis.pe p
    WHERE p.sec_type = {{sec_type}}
      AND p.date >= {{cutoff}}
      AND EXISTS (
          SELECT 1
          FROM analysis.pe b
          WHERE b.sec_type = {{bench_sec_type}}
            AND b.code = {{bench_code}}
            AND b.date = p.date
      )
      AND NOT EXISTS (
          SELECT 1
          FROM analysis.pe_ratio r
          WHERE r.sec_type = p.sec_type
            AND r.code = p.code
            AND r.date = p.date
      )
) AS pending
