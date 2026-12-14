-- MA-Spread "money_flow" extras group — one code's per-date money-flow
-- indicator rows PLUS the base statistics the indicators are computed
-- from (the MA-Spread page's Money-Flow Bases button group draws the
-- bases; the Short-Term Movs money-flow picks draw the indicators):
-- analysis.mov_ave_money_flow (the mov_ave_spread pipeline's money_flow
-- step, 2026-12-07 — VWAP / MFI / CMF / A-D over the close, the
-- published high/low and the house turnover), each row stamped with the
-- OHLCV input mode its source carried.
--
-- THE BASE COLUMNS (computed here from the joined bars source — the
-- same expressions the pipeline's TP / MFM conventions define; no CASE
-- — COALESCE / NULLIF / SIGN / LAG only):
--   tp          the TYPICAL PRICE (h+l+c)/3 where the range is
--               published, else the close — the VWAP / MFI price
--               basis. The COALESCE reproduces the pipeline's value
--               exactly: on an estimated bar high = low = close so the
--               formula degenerates to the close (its own value, not a
--               substitute), and a missing range would NULL the sum.
--   turnover    the day's trading amount (亿) — the volume basis every
--               family weights by. Scope-provided fragment; NULL on
--               industry / macro (their pipeline sources read no
--               turnover — the table stores ohl_only there; the
--               composite total is not the signals' basis). The house
--               convention "NULL or <= 0 reads as no turnover" applies
--               (placeholder 0-amount rows serve NULL, so the bases
--               gate exactly like the stored indicators).
--   signed_flow turnover × SIGN(tp − tp_prev) — MFI's raw money flow:
--               + when the typical price rose vs the prior row, − when
--               it fell, 0 on a tie; NULL while either side is unknown
--               (the first row, or no turnover).
--   mfm         (2·close − high − low) / (high − low) — the money-flow
--               MULTIPLIER, the close's position inside the day's
--               range in [−1, +1] (the CMF / A-D direction; the stored
--               ad_mfv is MFM × turnover). NULL where no range
--               publishes and on a zero-range bar (location undefined).
-- The ohlcv_input SMALLINT decodes to its label here — the only decode
-- boundary (labels never ride the pipeline frames). The close / high /
-- low / turnover join from the sec_type's own bars source (the same
-- tables the pipeline reads — the chart_ctes / chart_joins prefetched-
-- CTE machinery over the driving CTE d), and the A-D LINE — the
-- cumulative sum of ad_mfv, the A-D divergence rules' oscillator leg —
-- is a window sum (never stored: a running total of the stored flow;
-- NULL until the first row that publishes a range). The whole history
-- is served; the UI slices via dataZoom. NUMERICs cast float8
-- server-side.
-- Serves GET /api/analysis/mov-ave-spread/extras (metrics=money_flow).
-- args:
--   sec_type: value int — static.label_dim sec_type SMALLINT code (secTypeParam)
--   codes: value text[] — the code variants to chart (codeVariants)
--   chart_ctes: fragment — chartCtesSql (the bars tables the price reads)
--   chart_joins: fragment — chartJoinSql (joined onto the driving CTE d)
--   price_expr: fragment — SEC_SOURCES[sec_type].priceExpr
--   high_expr: fragment — SEC_SOURCES[sec_type].highExpr
--   low_expr: fragment — SEC_SOURCES[sec_type].lowExpr
--   turnover_expr: fragment — SEC_SOURCES[sec_type].tradingAmtExpr, or
--     NULL::double precision on industry / macro (see above)
--   input_mode_decode: fragment — labelDecodeSql("ohlcv_input", "f.input_mode")
WITH d AS (
  SELECT
    m.code,
    m.date,
    m.input_mode,
    m.vwap_20,
    m.vwap_60,
    m.vwap_month,
    m.vwap_20_sd,
    m.vwap_20_dev,
    m.mfi_6,
    m.mfi_10,
    m.mfi_14,
    m.mfi_20,
    m.ad_mfv,
    m.cmf_10,
    m.cmf_20,
    m.cmf_50,
    m.ad_osc,
    SUM(m.ad_mfv) OVER (
      PARTITION BY m.sec_type, m.code ORDER BY m.date
      ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS ad_line
  FROM analysis.mov_ave_money_flow m
  WHERE m.sec_type = {{sec_type}}
    AND m.code = ANY({{codes}}::text[])
),
{{chart_ctes}},
s AS (
  SELECT
    d.code,
    d.date,
    d.input_mode,
    d.vwap_20,
    d.vwap_60,
    d.vwap_month,
    d.vwap_20_sd,
    d.vwap_20_dev,
    d.mfi_6,
    d.mfi_10,
    d.mfi_14,
    d.mfi_20,
    d.ad_mfv,
    d.cmf_10,
    d.cmf_20,
    d.cmf_50,
    d.ad_osc,
    d.ad_line,
    {{price_expr}} AS close,
    -- a 0 high / low is a placeholder (e.g. a pre-listing ETF's zero
    -- rows), not a published range — NULL it so tp falls to the close
    -- and mfm reads undefined, matching the pipeline's range_known
    NULLIF({{high_expr}}, 0.0) AS high,
    NULLIF({{low_expr}}, 0.0) AS low,
    NULLIF(GREATEST({{turnover_expr}}, 0.0), 0.0) AS turnover
  FROM d
  {{chart_joins}}
),
f AS (
  SELECT
    s.*,
    COALESCE((s.high + s.low + s.close) / 3.0, s.close) AS tp,
    LAG(COALESCE((s.high + s.low + s.close) / 3.0, s.close)) OVER (
      PARTITION BY s.code ORDER BY s.date
    ) AS tp_prev
  FROM s
)
SELECT
  f.date,
  f.close,
  {{input_mode_decode}} AS input_mode,
  f.vwap_20::float8,
  f.vwap_60::float8,
  f.vwap_month::float8,
  f.vwap_20_sd::float8,
  f.vwap_20_dev::float8,
  f.mfi_6::float8,
  f.mfi_10::float8,
  f.mfi_14::float8,
  f.mfi_20::float8,
  f.ad_mfv::float8,
  f.cmf_10::float8,
  f.cmf_20::float8,
  f.cmf_50::float8,
  f.ad_osc::float8,
  f.ad_line::float8,
  f.tp::float8 AS tp,
  f.turnover::float8 AS turnover,
  (f.turnover * SIGN(f.tp - f.tp_prev))::float8 AS signed_flow,
  ((2.0 * f.close - f.high - f.low) / NULLIF(f.high - f.low, 0.0))::float8 AS mfm
FROM f
ORDER BY f.date
