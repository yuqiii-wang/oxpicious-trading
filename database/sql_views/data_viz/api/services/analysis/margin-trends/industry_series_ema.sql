-- Margin Trends 'industry' attribution — the EMA6 overlay of the NORMALIZED
-- margin curves (span 6, alpha = 2/(6+1), the industry-standard adjust=False
-- recursion y_t = a*x_t + (1-a)*y_{t-1} with y_0 = x_0 — the same
-- construction stats.*_tech_stats.ema6 uses for close — applied to the
-- displayed member-average curve).
--
-- ONLY CALCULATED NORMALIZED (user-directed 2026-12-12): the curve is the
-- NORMALIZED pair only — per side NULLIF(COALESCE(a_norm, 0) +
-- COALESCE(b_norm, 0), 0) — the same derivation the raw-vs-normalized
-- toggle plots (sumSides in margin-trends.ts; the two sides' averages are
-- SUMMED, not averaged together), for BOTH the balance and the buy curve.
-- Raw-mode requests never fetch this view.
--
-- MEMBER-DELTA CHANGE DATES ARE EXCLUDED (user-directed 2026-12-12 "skip
-- member change date"): a date whose per-side member count differs from the
-- previous date's on EITHER side is a population jump behind the averages,
-- not margin behavior — the SAME detection as industry_series_gaps.sql
-- (per side COALESCE(ROUND(balance / NULLIF(norm, 0)), 0), LAG over date;
-- LAG NULL on the history head COALESCEs to "unchanged", so the first row
-- always seeds the recursion). Exclusion is BOTH: the date contributes NO
-- input to the recursion (the EMA continues from the last stable date — the
-- jump never blends into the average) and its own EMA6 value is NULL (the
-- line breaks there, where the chart's member-change dots mark the jump).
-- A NULL-curve date (an all-null normalized day) is excluded the same way.
--
-- The recursion is a WITH RECURSIVE walk over the stable non-null dates
-- (window functions cannot express the recursive EMA): one walk per curve
-- (balance + buy — their non-null dates may differ), each row finding its
-- successor with a LATERAL "next stable row" probe over the seeded rows.
--
-- Serves GET /api/analysis/margin-trends/industry-series
-- (?attribution=industry&normalize=true — the response rows' ema6 field).
-- args:
--   industry_id: value text — the industry whose normalized curves to EMA
WITH RECURSIVE mcurve AS MATERIALIZED (
  SELECT mi.date,
         NULLIF(COALESCE(mi.stock_margin_balance_norm, 0)
                + COALESCE(mi.etf_margin_balance_norm, 0), 0) AS curve_bal,
         NULLIF(COALESCE(mi.stock_margin_buy_norm, 0)
                + COALESCE(mi.etf_margin_buy_norm, 0), 0) AS curve_buy,
         COALESCE(ROUND(mi.stock_margin_balance
                        / NULLIF(mi.stock_margin_balance_norm, 0)), 0)::int
           AS stock_members,
         COALESCE(ROUND(mi.etf_margin_balance
                        / NULLIF(mi.etf_margin_balance_norm, 0)), 0)::int
           AS etf_members
  FROM analysis.margin_industry_stats mi
  WHERE mi.industry_id = {{industry_id}}::text
),
mflag AS MATERIALIZED (
  SELECT date, curve_bal, curve_buy,
         -- member_changed = EITHER side's member count differs from the
         -- previous date's (a population jump behind the averages) —
         -- never NULL (the COALESCE pins the history head to "unchanged").
         NOT COALESCE(stock_members = LAG(stock_members) OVER (ORDER BY date), TRUE)
           OR NOT COALESCE(etf_members = LAG(etf_members) OVER (ORDER BY date), TRUE)
           AS member_changed
  FROM mcurve
),
-- Stable NON-NULL curve rows, position-numbered — each walk's input.
bal_seed AS MATERIALIZED (
  SELECT date, curve_bal,
         ROW_NUMBER() OVER (ORDER BY date) AS rn
  FROM mflag
  WHERE NOT member_changed AND curve_bal IS NOT NULL
),
buy_seed AS MATERIALIZED (
  SELECT date, curve_buy,
         ROW_NUMBER() OVER (ORDER BY date) AS rn
  FROM mflag
  WHERE NOT member_changed AND curve_buy IS NOT NULL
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
-- One row per date — excluded dates (member-change / null-curve days) carry
-- NULL EMA values (the LEFT JOIN finds no walk row for them).
SELECT m.date,
       ROUND(b.ema6, 4) AS ema6_bal,
       ROUND(y.ema6, 4) AS ema6_buy
FROM mflag m
LEFT JOIN bal_ema b ON b.date = m.date
LEFT JOIN buy_ema y ON y.date = m.date
ORDER BY m.date
