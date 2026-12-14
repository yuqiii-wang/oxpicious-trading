-- Margin Trends 'industry' attribution — the Roof/Floor-GAPS overlay of the
-- NORMALIZED margin curves (the ma-spread Roof/Floor Gaps row's read-time
-- gap logic — ohlcGapCteSql in mov-ave-spreads/ohlc-pivot.ts — applied to
-- the member-average curve):
--   gap low  = curve − trailing-W rolling MIN(curve)  (≥ 0 — distance off
--              the window floor)
--   gap high = curve − trailing-W rolling MAX(curve)  (≤ 0 — distance off
--              the window roof)
-- per window W in the ma-spread gap windows 60 / 120 / 252 / 504 / 756 /
-- 1260 trading rows (ROWS frame ending inclusive at the row, truncated at
-- the history head — the ma-spread contract).
--
-- MEMBER-DELTA CHANGE DATES ARE EXCLUDED (user-directed 2026-12-12): a date
-- whose per-side member count differs from the previous date's on EITHER
-- side is a population jump behind the averages, not margin behavior. The
-- member count is derived exactly like margin-trends.ts' sideMembers —
-- per side COALESCE(ROUND(balance / NULLIF(norm, 0)), 0) — so the excluded
-- dates are the same population shifts the chart's member-change dots
-- mark. Exclusion is BOTH: the date contributes to NO window (its curve
-- value is NULLIF'd away inside the MIN/MAX aggregates, so a structural
-- jump can never become the range extreme) and its own gap values are NULL
-- (the gap lines break there). The NULLing has no CASE — the gap expression
-- is multiplied by NULLIF(1, member_changed::int) (1 when stable, NULL when
-- changed; NULL propagates). NULL curve rows (an all-null/zero normalized
-- day) yield NULL gaps and contribute nothing to the aggregates naturally.
--
-- The curve is the NORMALIZED pair only — per side
-- NULLIF(COALESCE(a_norm, 0) + COALESCE(b_norm, 0), 0) — the same
-- derivation the raw-vs-normalized toggle plots (sumSides in
-- margin-trends.ts; the two sides' averages are SUMMED, not averaged
-- together), for BOTH the balance and the buy curve. Raw-mode requests
-- never fetch this view ("only apply on normalized mode").
--
-- Serves GET /api/analysis/margin-trends/industry-series
-- (?attribution=industry&normalize=true — the response rows' gaps field).
-- args:
--   industry_id: value text — the industry whose normalized curves to gap
WITH mcurve AS MATERIALIZED (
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
         -- previous date's (a population jump behind the averages). LAG
         -- NULL on the history head COALESCEs to "unchanged", so the
         -- first row keeps the ma-spread truncated-window behavior.
         NOT COALESCE(stock_members = LAG(stock_members) OVER (ORDER BY date), TRUE)
           OR NOT COALESCE(etf_members = LAG(etf_members) OVER (ORDER BY date), TRUE)
           AS member_changed
  FROM mcurve
),
mgap AS MATERIALIZED (
  SELECT date,
    (curve_bal - MIN(curve_bal * NULLIF(1, member_changed::int)) OVER w60)
      * NULLIF(1, member_changed::int) AS gap_bal_low_60d,
    (curve_bal - MAX(curve_bal * NULLIF(1, member_changed::int)) OVER w60)
      * NULLIF(1, member_changed::int) AS gap_bal_high_60d,
    (curve_buy - MIN(curve_buy * NULLIF(1, member_changed::int)) OVER w60)
      * NULLIF(1, member_changed::int) AS gap_buy_low_60d,
    (curve_buy - MAX(curve_buy * NULLIF(1, member_changed::int)) OVER w60)
      * NULLIF(1, member_changed::int) AS gap_buy_high_60d,
    (curve_bal - MIN(curve_bal * NULLIF(1, member_changed::int)) OVER w120)
      * NULLIF(1, member_changed::int) AS gap_bal_low_120d,
    (curve_bal - MAX(curve_bal * NULLIF(1, member_changed::int)) OVER w120)
      * NULLIF(1, member_changed::int) AS gap_bal_high_120d,
    (curve_buy - MIN(curve_buy * NULLIF(1, member_changed::int)) OVER w120)
      * NULLIF(1, member_changed::int) AS gap_buy_low_120d,
    (curve_buy - MAX(curve_buy * NULLIF(1, member_changed::int)) OVER w120)
      * NULLIF(1, member_changed::int) AS gap_buy_high_120d,
    (curve_bal - MIN(curve_bal * NULLIF(1, member_changed::int)) OVER w252)
      * NULLIF(1, member_changed::int) AS gap_bal_low_252d,
    (curve_bal - MAX(curve_bal * NULLIF(1, member_changed::int)) OVER w252)
      * NULLIF(1, member_changed::int) AS gap_bal_high_252d,
    (curve_buy - MIN(curve_buy * NULLIF(1, member_changed::int)) OVER w252)
      * NULLIF(1, member_changed::int) AS gap_buy_low_252d,
    (curve_buy - MAX(curve_buy * NULLIF(1, member_changed::int)) OVER w252)
      * NULLIF(1, member_changed::int) AS gap_buy_high_252d,
    (curve_bal - MIN(curve_bal * NULLIF(1, member_changed::int)) OVER w504)
      * NULLIF(1, member_changed::int) AS gap_bal_low_504d,
    (curve_bal - MAX(curve_bal * NULLIF(1, member_changed::int)) OVER w504)
      * NULLIF(1, member_changed::int) AS gap_bal_high_504d,
    (curve_buy - MIN(curve_buy * NULLIF(1, member_changed::int)) OVER w504)
      * NULLIF(1, member_changed::int) AS gap_buy_low_504d,
    (curve_buy - MAX(curve_buy * NULLIF(1, member_changed::int)) OVER w504)
      * NULLIF(1, member_changed::int) AS gap_buy_high_504d,
    (curve_bal - MIN(curve_bal * NULLIF(1, member_changed::int)) OVER w756)
      * NULLIF(1, member_changed::int) AS gap_bal_low_756d,
    (curve_bal - MAX(curve_bal * NULLIF(1, member_changed::int)) OVER w756)
      * NULLIF(1, member_changed::int) AS gap_bal_high_756d,
    (curve_buy - MIN(curve_buy * NULLIF(1, member_changed::int)) OVER w756)
      * NULLIF(1, member_changed::int) AS gap_buy_low_756d,
    (curve_buy - MAX(curve_buy * NULLIF(1, member_changed::int)) OVER w756)
      * NULLIF(1, member_changed::int) AS gap_buy_high_756d,
    (curve_bal - MIN(curve_bal * NULLIF(1, member_changed::int)) OVER w1260)
      * NULLIF(1, member_changed::int) AS gap_bal_low_1260d,
    (curve_bal - MAX(curve_bal * NULLIF(1, member_changed::int)) OVER w1260)
      * NULLIF(1, member_changed::int) AS gap_bal_high_1260d,
    (curve_buy - MIN(curve_buy * NULLIF(1, member_changed::int)) OVER w1260)
      * NULLIF(1, member_changed::int) AS gap_buy_low_1260d,
    (curve_buy - MAX(curve_buy * NULLIF(1, member_changed::int)) OVER w1260)
      * NULLIF(1, member_changed::int) AS gap_buy_high_1260d
  FROM mflag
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
FROM mgap
ORDER BY date
