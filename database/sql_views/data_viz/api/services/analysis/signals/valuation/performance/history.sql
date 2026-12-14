-- Valuation PERFORMANCE HISTORY — one security's DATED FORECAST runs of
-- ONE valuation type, newest first (analysis_signals.valuation_performance: a
-- run stands on each MONTH END of the curve and states, per rule,
-- TARGET and horizon, the high / low the target curve reaches over the
-- next horizon rows after that date; the TARGET dim, 2026-12-07: 0 curve
-- = the rule's own valuation curve, 1 underlying = the security's
-- underlying movement curve, no benchmark — the price chain / composite
-- level on equity, the raw yield on debt). One row per (date, valuation
-- sub type, target, horizon); `side` is the side in force on the date
-- (NULL = neither). The page's PERFORMANCE HISTORY panel below the chart
-- lists the 1y / 2y / 3y / 5y highs and lows of the picked month end —
-- BOTH targets merged into one table (2026-12-07 user-directed "merge
-- underlying and curve to in one table of list ... no switch btn"; the
-- latest date's run by default); each extreme also carries its
-- first-arrival offset fwd_high_rows / fwd_low_rows — the grid rows
-- after the date at which the target FIRST reached it (user-directed
-- "split the window to show since monthly end, how many days to pass to
-- reach max/min over the window time"). A forecast is realized once
-- its horizon has elapsed, live (the extremes so far) before that, and
-- EMPTY when fewer than one month of rows follows the date. Empty until
-- the curve has a completed month — the "not evaluated yet" state.
-- Serves GET /api/analysis/signals/valuation/performance
-- args:
--   sec_type:        value smallint — static.label_dim 'sec_type' code
--   codes:           value text[] — the security's STORED code forms (a
--                    stock's bare pick = its suffix variants; etf / index /
--                    industry / debt keys are one form)
--   valuation_type:  value smallint — static.label_dim 'valuation_type' code
--   sub_type_decode: fragment — labelDecodeSql('valuation_sub_type', 'p.valuation_sub_type')
--   horizon_decode:  fragment — labelDecodeSql('valuation_horizon', 'p.horizon')
--   side_decode:     fragment — labelDecodeSql('valuation_side', 'p.side')
--   target_decode:   fragment — labelDecodeSql('valuation_target', 'p.target')
    SELECT p.date,
           p.valuation_sub_type,
           {{sub_type_decode}} AS valuation_sub_type_label,
           p.target,
           {{target_decode}} AS target_label,
           p.horizon,
           {{horizon_decode}} AS horizon_label,
           p.side,
           {{side_decode}} AS side_label,
           p.horizon_rows,
           p.fwd_high,
           p.fwd_high_rows,
           p.fwd_low,
           p.fwd_low_rows,
           p.fwd_rows,
           p.rule_params,
           p.created_at
    FROM analysis_signals.valuation_performance p
    WHERE p.sec_type = {{sec_type}}::smallint
      AND p.code = ANY({{codes}}::text[])
      AND p.valuation_type = {{valuation_type}}::smallint
    ORDER BY p.date DESC, p.valuation_sub_type, p.target, p.horizon
