-- Valuation PERFORMANCE — the LATEST date's run: each (rule, target,
-- horizon)'s forecast as of the security's newest MONTH END, every
-- valuation type (analysis_signals.valuation_performance: the DATED FORECASTS —
-- per TARGET and horizon the high / low the target curve reaches over
-- the next horizon rows after the month end; the TARGET dim, 2026-12-07:
-- 0 curve = the rule's own valuation curve, 1 underlying = the security's
-- underlying movement curve, no benchmark). `side` is the side in force
-- on that date (NULL = neither). The rules service merges the
-- CURVE-target rows onto their rule rows as the evidence (the service
-- filters target); the underlying rows ride along for the rule details'
-- second dim. The newest month end's forecast can be EMPTY — fewer than
-- one month of rows has passed since it (fwd_high / fwd_low NULL).
-- Serves GET /api/analysis/signals/valuation/rules (the per-rule evidence)
-- args:
--   sec_type:        value smallint — static.label_dim 'sec_type' code
--   codes:           value text[] — the security's STORED code forms (a
--                    stock's bare pick = its suffix variants; etf / index /
--                    industry / debt keys are one form)
--   sub_type_decode: fragment — labelDecodeSql('valuation_sub_type', 'p.valuation_sub_type')
--   horizon_decode:  fragment — labelDecodeSql('valuation_horizon', 'p.horizon')
--   side_decode:     fragment — labelDecodeSql('valuation_side', 'p.side')
--   target_decode:   fragment — labelDecodeSql('valuation_target', 'p.target')
    SELECT DISTINCT ON (p.code, p.valuation_type, p.valuation_sub_type,
                        p.target, p.horizon)
           p.valuation_type,
           p.valuation_sub_type,
           {{sub_type_decode}} AS valuation_sub_type_label,
           p.target,
           {{target_decode}} AS target_label,
           p.horizon,
           {{horizon_decode}} AS horizon_label,
           p.side,
           {{side_decode}} AS side_label,
           p.date,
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
      -- the latest date's run: every (target, horizon) as of the SAME
      -- month end, the security's newest run date of the type AND target
      -- (both targets share the curve's date grid, so the per-target max
      -- keeps them aligned)
      AND p.date = (
            SELECT MAX(q.date) FROM analysis_signals.valuation_performance q
            WHERE q.sec_type = p.sec_type
              AND q.code = p.code
              AND q.valuation_type = p.valuation_type
              AND q.target = p.target)
    ORDER BY p.code, p.valuation_type, p.valuation_sub_type, p.target,
             p.horizon, p.date DESC
