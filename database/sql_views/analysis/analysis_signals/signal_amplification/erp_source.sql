-- The signal-amplification tier's ERP source frame (the 'erp' parent
-- type, 2026-11-29 — user-directed "study if it could get used as
-- signal amplification", the equity side "only study about broad market
-- index such as 沪深300"): one row per trading day with the
-- EQUITY-BOND PREMIUM (股债性价比) of the broad-market SOURCE index and
-- its channel — analysis.debt_equity_premium (erp = 100/PE − the 10Y CGB
-- yield; erp_z / erp_std its rolling 3-year (756-row) z-score channel,
-- erp_pct the expanding percentile). Every measure cast ::float8 at the
-- source (NUMERIC arrives as Decimal otherwise) and aliased to the
-- anatomy frame's column names (the fetched frame takes its columns
-- from these output names). The premium is MARKET-level context (the
-- sell-side textbook input is the 沪深300 premium), so the state is
-- identical for every code: ErpAnatomy LEFT joins it per DATE onto the
-- ohlcv anatomy frame (the NewsAnatomy convention) and each code's
-- amplifiers measure against its own anatomy. Dates absent from the
-- premium (before the source index's PE history, or the channel's
-- 250-observation warm-up) keep NULL state columns — no erp amplifier
-- can fire there (the engine's masks are NaN-safe).
-- serves: analysis.analysis_signals.signal_amplification (ErpAnatomy)
-- args:
--   source_code: value text — the broad-market source index's code
--                (config AMP_ERP_SOURCE_CODE, the 沪深300 flagship)
SELECT extract(epoch from date)::float8 AS date,
       erp::float8                    AS erp,
       erp_z_756::float8              AS erp_z,
       erp_std_756::float8            AS erp_std,
       erp_pct_rank::float8           AS erp_pct
FROM analysis.debt_equity_premium
WHERE code = {{source_code}}
  AND erp IS NOT NULL
ORDER BY date ASC
