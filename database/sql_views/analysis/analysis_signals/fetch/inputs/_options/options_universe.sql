-- The options signal families' DATA-DRIVEN universe (options_vix /
-- options_wall, 2026-12-15): the option UNDERLYINGS at the sec_type on
-- the measured venues — the stats.options_terms underlyings whose
-- target type maps to the run's sec_type (INDEX -> index, ETF -> etf;
-- config OPTIONS_TARGET_SEC_TYPE), on the exchanges the study's
-- evidence covers (config OPTIONS_UNIVERSE_EXCHANGES: CFFEX + SZSE —
-- the SSE ETF chains are set aside: 52 sessions, and an accumulated-
-- volume OI estimator instead of open interest), and with at least one
-- vol-index row (a code the options pipeline has not built cannot
-- trigger). The default --codes 'all' run takes the whole universe;
-- a NAMED --codes scope (test / an explicit list) NARROWS it (the
-- seesaw precedent — a scoped run stays small); a new listing joins
-- by itself.
-- Serves analysis/analysis_signals/fetch/inputs/_options.py
-- resolve_options_universe.
-- args:
--   target_type: value text — stats.options_terms.underlying_target_type
--     of the run's sec_type
--   exchanges: value text[] — the measured venues
--     (config OPTIONS_UNIVERSE_EXCHANGES)
SELECT DISTINCT t.underlying_code AS code
FROM stats.options_terms t
WHERE t.underlying_target_type = {{target_type}}::text
  AND t.exchange = ANY({{exchanges}}::text[])
  AND EXISTS (
      SELECT 1
      FROM analysis.options_vol_index v
      WHERE v.underlying_code = t.underlying_code
  )
ORDER BY code ASC
