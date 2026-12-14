-- Margin Trends 'exchange' attribution — the EMA6 overlay of the exchange's
-- OFFICIAL market-wide margin totals (span 6, alpha = 2/(6+1), the
-- industry-standard adjust=False recursion y_t = a*x_t + (1-a)*y_{t-1} with
-- y_0 = x_0 — the same construction stats.*_tech_stats.ema6 uses for close,
-- and the same walk the industry view industry_series_ema.sql runs).
--
-- The exchange totals carry NO contributing-membership, so there is no
-- member-change exclusion here — the recursion walks the non-null curve
-- dates only (a NULL-curve day — a missing/empty summary export — is
-- excluded: no input, NULL value, the line breaks).
--
-- Serves GET /api/analysis/margin-trends/industry-series
-- (?attribution=exchange — the response rows' ema6 field; the overlay
-- group rides the exchange scope directly, no normalized mode).
-- args:
--   exchange: value text — the exchange code ('SS' | 'SZ') whose totals
--     curve to EMA
WITH RECURSIVE ecurve AS MATERIALIZED (
  SELECT e.date,
         NULLIF(COALESCE(e.rz_balance, 0), 0) AS curve_bal,
         NULLIF(COALESCE(e.rz_buy, 0), 0) AS curve_buy
  FROM analysis.exchange_margin_summary e
  WHERE e.exchange = {{exchange}}::text
),
-- Non-NULL curve rows, position-numbered — each walk's input.
bal_seed AS MATERIALIZED (
  SELECT date, curve_bal,
         ROW_NUMBER() OVER (ORDER BY date) AS rn
  FROM ecurve
  WHERE curve_bal IS NOT NULL
),
buy_seed AS MATERIALIZED (
  SELECT date, curve_buy,
         ROW_NUMBER() OVER (ORDER BY date) AS rn
  FROM ecurve
  WHERE curve_buy IS NOT NULL
),
-- alpha = 2 / (span + 1) for span 6; y_0 = x_0 (adjust=False).
bal_ema AS (
  SELECT rn, date, curve_bal AS ema6 FROM bal_seed WHERE rn = 1
  UNION ALL
  SELECT s.rn, s.date,
         2.0::numeric / 7.0 * s.curve_bal
           + (1 - 2.0::numeric / 7.0) * e.ema6
  FROM bal_ema e
  JOIN LATERAL (
    SELECT rn, date, curve_bal FROM bal_seed
    WHERE rn > e.rn ORDER BY rn LIMIT 1
  ) s ON TRUE
),
buy_ema AS (
  SELECT rn, date, curve_buy AS ema6 FROM buy_seed WHERE rn = 1
  UNION ALL
  SELECT s.rn, s.date,
         2.0::numeric / 7.0 * s.curve_buy
           + (1 - 2.0::numeric / 7.0) * e.ema6
  FROM buy_ema e
  JOIN LATERAL (
    SELECT rn, date, curve_buy FROM buy_seed
    WHERE rn > e.rn ORDER BY rn LIMIT 1
  ) s ON TRUE
)
-- One row per date — excluded dates (null-curve days) carry NULL values
-- (the LEFT JOIN finds no walk row for them).
SELECT m.date,
       ROUND(b.ema6, 4) AS ema6_bal,
       ROUND(y.ema6, 4) AS ema6_buy
FROM ecurve m
LEFT JOIN bal_ema b ON b.date = m.date
LEFT JOIN buy_ema y ON y.date = m.date
ORDER BY m.date
