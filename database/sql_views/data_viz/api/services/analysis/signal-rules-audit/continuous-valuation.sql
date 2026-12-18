-- serves: GET /api/analysis/signals-audit/continuous?kind=valuation&sec_type=index&period=<year>
-- The CONTINUOUS VALUATION rules' per-year audit (the Signal Rules
-- Audit page's continuous section, Valuation kind): one row per rule
-- (type × sub type) per TARGET × HORIZON — the month-end forecast
-- runs' side balance (cheap / expensive run counts — the census block,
-- repeated across the rule's target/horizon rows by construction) and
-- their side separation over the codes with COMPLETE windows on both
-- sides (the cheap side's forward high vs the expensive side's, and
-- the forward-low mirror).
-- args:
--   sec_type: value smallint — the audit's security scope (0=etf 1=index 2=stock)
--   period: value int — the calendar year (the run-date year; the panel
--     is period-scoped — "all" resolves to the newest year)
--   valuation_type_decode: fragment — labelDecodeSql("valuation_type", "a.valuation_type")
--   valuation_sub_type_decode: fragment — labelDecodeSql("valuation_sub_type", "a.valuation_sub_type")
--   target_decode: fragment — labelDecodeSql("valuation_target", "a.target")
--   horizon_decode: fragment — labelDecodeSql("valuation_horizon", "a.horizon")
SELECT a.sec_type,
       a.period,
       a.period_start,
       a.period_end,
       a.valuation_type,
       {{valuation_type_decode}}      AS valuation_type_label,
       a.valuation_sub_type,
       {{valuation_sub_type_decode}}  AS valuation_sub_type_label,
       a.target,
       {{target_decode}}              AS target_label,
       a.horizon,
       {{horizon_decode}}             AS horizon_label,
       a.n_curves,
       a.n_runs,
       a.n_cheap,
       a.n_expensive,
       a.n_side_null,
       a.n_sep_codes,
       a.sep_high_share,
       a.sep_low_share,
       a.mean_high_cheap,
       a.mean_high_expensive,
       a.mean_low_cheap,
       a.mean_low_expensive,
       a.computed_at
FROM analysis_signals.valuation_audit a
WHERE a.sec_type = {{sec_type}}::smallint
  AND a.period = {{period}}::int
ORDER BY a.valuation_type, a.valuation_sub_type, a.target, a.horizon
