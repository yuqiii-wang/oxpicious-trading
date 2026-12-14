-- MA-Spread "money_flow" extras group — the AVAILABILITY FACTS of one
-- code's money-flow rows: what the security's source carries and which
-- of the four indicator families are computable from it (the
-- Short-Term Movs signal pick DISABLES a family whose OHLCV inputs the
-- security lacks — 2026-12-07). The per-family counts mirror the
-- analysis_signals universe rule (resolve_money_flow_universe /
-- MONEY_FLOW_READY_SQL): a family is computable where its source column
-- is defined on at least one row — vwap and mfi need turnover + close,
-- cmf and ad the published high/low as well. No rows at all = the step
-- has not built the code (or its source is empty). The *_recent columns
-- are the same input facts over the trailing 60 rows (the window the
-- charts open on): a security whose turnover stopped lately keeps its
-- history's families computable but reads "no recent turnover" here.
-- One row; every count 0 and the dates NULL when the code has no rows.
-- Serves GET /api/analysis/mov-ave-spread/extras (metrics=money_flow).
-- args:
--   sec_type: value int — static.label_dim sec_type SMALLINT code (secTypeParam)
--   codes: value text[] — the code variants to chart (codeVariants)
--   m_ohlcv / m_close_volume / m_ohlc_only / m_close_only: value int —
--     the ohlcv_input SMALLINT codes (LABEL_CODE.ohlcv_input)
WITH d AS (
  SELECT
    m.date,
    m.input_mode,
    m.vwap_20,
    m.mfi_14,
    m.cmf_20,
    m.ad_mfv,
    ROW_NUMBER() OVER (ORDER BY m.date DESC) AS rn
  FROM analysis.mov_ave_money_flow m
  WHERE m.sec_type = {{sec_type}}
    AND m.code = ANY({{codes}}::text[])
)
SELECT
  COUNT(*) AS rows_total,
  MAX(d.date) AS latest_date,
  COUNT(*) FILTER (WHERE d.input_mode = {{m_ohlcv}}) AS rows_ohlcv,
  COUNT(*) FILTER (WHERE d.input_mode = {{m_close_volume}}) AS rows_close_volume,
  COUNT(*) FILTER (WHERE d.input_mode = {{m_ohlc_only}}) AS rows_ohlc_only,
  COUNT(*) FILTER (WHERE d.input_mode = {{m_close_only}}) AS rows_close_only,
  COUNT(*) FILTER (WHERE d.rn <= 60 AND d.input_mode = {{m_ohlcv}}) AS recent_ohlcv,
  COUNT(*) FILTER (WHERE d.rn <= 60 AND d.input_mode = {{m_close_volume}}) AS recent_close_volume,
  COUNT(*) FILTER (WHERE d.rn <= 60 AND d.input_mode = {{m_ohlc_only}}) AS recent_ohlc_only,
  COUNT(*) FILTER (WHERE d.rn <= 60 AND d.input_mode = {{m_close_only}}) AS recent_close_only,
  COUNT(d.vwap_20) AS rows_vwap,
  MAX(d.date) FILTER (WHERE d.vwap_20 IS NOT NULL) AS latest_vwap_date,
  COUNT(d.mfi_14) AS rows_mfi,
  MAX(d.date) FILTER (WHERE d.mfi_14 IS NOT NULL) AS latest_mfi_date,
  COUNT(d.cmf_20) AS rows_cmf,
  MAX(d.date) FILTER (WHERE d.cmf_20 IS NOT NULL) AS latest_cmf_date,
  COUNT(d.ad_mfv) AS rows_ad,
  MAX(d.date) FILTER (WHERE d.ad_mfv IS NOT NULL) AS latest_ad_date
FROM d
