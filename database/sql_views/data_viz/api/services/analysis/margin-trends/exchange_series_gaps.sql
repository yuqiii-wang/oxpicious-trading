-- Margin Trends 'exchange' attribution — the Roof/Floor-GAPS overlay of the
-- exchange's OFFICIAL market-wide margin totals (the ma-spread Roof/Floor
-- Gaps row's read-time gap logic — the same columns the industry view
-- industry_series_gaps.sql serves, applied to the exchange totals curve):
--   gap low  = curve − trailing-W rolling MIN(curve)  (≥ 0 — distance off
--              the window floor)
--   gap high = curve − trailing-W rolling MAX(curve)  (≤ 0 — distance off
--              the window roof)
-- per window W in the ma-spread gap windows 60 / 120 / 252 / 504 / 756 /
-- 1260 trading rows (ROWS frame ending inclusive at the row, truncated at
-- the history head — the ma-spread contract).
--
-- The exchange curve carries NO contributing-membership (the totals are
-- exchange-official, not member averages), so there is no member-change
-- exclusion here — the only break is a NULL-curve day (a missing/empty
-- summary export yields NULL gaps naturally: the aggregate ignores NULL
-- frame values, and the row's own NULL curve NULLs its gap).
--
-- Serves GET /api/analysis/margin-trends/industry-series
-- (?attribution=exchange — the response rows' gaps field; the overlay
-- group rides the exchange scope directly, no normalized mode).
-- args:
--   exchange: value text — the exchange code ('SS' | 'SZ') whose totals
--     curve to gap
WITH ecurve AS MATERIALIZED (
  SELECT e.date,
         NULLIF(COALESCE(e.rz_balance, 0), 0) AS curve_bal,
         NULLIF(COALESCE(e.rz_buy, 0), 0) AS curve_buy
  FROM analysis.exchange_margin_summary e
  WHERE e.exchange = {{exchange}}::text
),
egap AS MATERIALIZED (
  SELECT date,
    (curve_bal - MIN(curve_bal) OVER w60)  AS gap_bal_low_60d,
    (curve_bal - MAX(curve_bal) OVER w60)  AS gap_bal_high_60d,
    (curve_buy - MIN(curve_buy) OVER w60)  AS gap_buy_low_60d,
    (curve_buy - MAX(curve_buy) OVER w60)  AS gap_buy_high_60d,
    (curve_bal - MIN(curve_bal) OVER w120) AS gap_bal_low_120d,
    (curve_bal - MAX(curve_bal) OVER w120) AS gap_bal_high_120d,
    (curve_buy - MIN(curve_buy) OVER w120) AS gap_buy_low_120d,
    (curve_buy - MAX(curve_buy) OVER w120) AS gap_buy_high_120d,
    (curve_bal - MIN(curve_bal) OVER w252) AS gap_bal_low_252d,
    (curve_bal - MAX(curve_bal) OVER w252) AS gap_bal_high_252d,
    (curve_buy - MIN(curve_buy) OVER w252) AS gap_buy_low_252d,
    (curve_buy - MAX(curve_buy) OVER w252) AS gap_buy_high_252d,
    (curve_bal - MIN(curve_bal) OVER w504) AS gap_bal_low_504d,
    (curve_bal - MAX(curve_bal) OVER w504) AS gap_bal_high_504d,
    (curve_buy - MIN(curve_buy) OVER w504) AS gap_buy_low_504d,
    (curve_buy - MAX(curve_buy) OVER w504) AS gap_buy_high_504d,
    (curve_bal - MIN(curve_bal) OVER w756) AS gap_bal_low_756d,
    (curve_bal - MAX(curve_bal) OVER w756) AS gap_bal_high_756d,
    (curve_buy - MIN(curve_buy) OVER w756) AS gap_buy_low_756d,
    (curve_buy - MAX(curve_buy) OVER w756) AS gap_buy_high_756d,
    (curve_bal - MIN(curve_bal) OVER w1260) AS gap_bal_low_1260d,
    (curve_bal - MAX(curve_bal) OVER w1260) AS gap_bal_high_1260d,
    (curve_buy - MIN(curve_buy) OVER w1260) AS gap_buy_low_1260d,
    (curve_buy - MAX(curve_buy) OVER w1260) AS gap_buy_high_1260d
  FROM ecurve
  WINDOW
    -- A frame-carrying named window is referenced WITHOUT parentheses
    -- (PG rejects OVER (w60) when the definition has a frame clause).
    w60   AS (ORDER BY date ROWS BETWEEN 59   PRECEDING AND CURRENT ROW),
    w120  AS (ORDER BY date ROWS BETWEEN 119  PRECEDING AND CURRENT ROW),
    w252  AS (ORDER BY date ROWS BETWEEN 251  PRECEDING AND CURRENT ROW),
    w504  AS (ORDER BY date ROWS BETWEEN 503  PRECEDING AND CURRENT ROW),
    w756  AS (ORDER BY date ROWS BETWEEN 755  PRECEDING AND CURRENT ROW),
    w1260 AS (ORDER BY date ROWS BETWEEN 1259 PRECEDING AND CURRENT ROW)
)
SELECT date,
       gap_bal_low_60d, gap_bal_high_60d,
       gap_buy_low_60d, gap_buy_high_60d,
       gap_bal_low_120d, gap_bal_high_120d,
       gap_buy_low_120d, gap_buy_high_120d,
       gap_bal_low_252d, gap_bal_high_252d,
       gap_buy_low_252d, gap_buy_high_252d,
       gap_bal_low_504d, gap_bal_high_504d,
       gap_buy_low_504d, gap_buy_high_504d,
       gap_bal_low_756d, gap_bal_high_756d,
       gap_buy_low_756d, gap_buy_high_756d,
       gap_bal_low_1260d, gap_bal_high_1260d,
       gap_buy_low_1260d, gap_buy_high_1260d
FROM egap
ORDER BY date
