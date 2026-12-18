-- serves: GET /api/analysis/signals-audit/continuous?kind=risks&sec_type=index&period=<year>
-- The CONTINUOUS RISK rules' per-year audit (the continuous section's
-- Risks kind — the structural twin of continuous-valuation.sql): one
-- row per rule (type × sub type) per TARGET × HORIZON — the month-end
-- forecast runs' side balance (high / low run counts — the census
-- block, repeated across the rule's target/horizon rows by
-- construction) and their side separation over the codes with COMPLETE
-- windows on both sides (the high side's forward high vs the low
-- side's, and the forward-low mirror).
-- args:
--   sec_type: value smallint — the audit's security scope (0=etf 1=index 2=stock)
--   period: value int — the calendar year (the run-date year)
--   risk_type_decode: fragment — labelDecodeSql("risk_type", "a.risk_type")
--   risk_sub_type_decode: fragment — labelDecodeSql("risk_sub_type", "a.risk_sub_type")
--   target_decode: fragment — labelDecodeSql("risk_target", "a.target")
--   horizon_decode: fragment — labelDecodeSql("risk_horizon", "a.horizon")
SELECT a.sec_type,
       a.period,
       a.period_start,
       a.period_end,
       a.risk_type,
       {{risk_type_decode}}           AS risk_type_label,
       a.risk_sub_type,
       {{risk_sub_type_decode}}       AS risk_sub_type_label,
       a.target,
       {{target_decode}}              AS target_label,
       a.horizon,
       {{horizon_decode}}             AS horizon_label,
       a.n_curves,
       a.n_runs,
       a.n_high,
       a.n_low,
       a.n_side_null,
       a.n_sep_codes,
       a.sep_high_share,
       a.sep_low_share,
       a.mean_high_high,
       a.mean_high_low,
       a.mean_low_high,
       a.mean_low_low,
       a.computed_at
FROM analysis_signals.risk_audit a
WHERE a.sec_type = {{sec_type}}::smallint
  AND a.period = {{period}}::int
ORDER BY a.risk_type, a.risk_sub_type, a.target, a.horizon
