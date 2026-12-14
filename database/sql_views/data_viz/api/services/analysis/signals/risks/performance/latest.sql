-- Risk PERFORMANCE — the LATEST date's run: each (rule, target,
-- horizon)'s forecast as of the security's newest MONTH END, every
-- risk type (analysis_signals.risk_performance).
-- Serves GET /api/analysis/signals/risks/rules (the per-rule evidence)
-- args:
--   sec_type:        value smallint — static.label_dim 'sec_type' code
--   codes:           value text[] — the security's STORED code forms
--   sub_type_decode: fragment — labelDecodeSql('risk_sub_type', 'p.risk_sub_type')
--   horizon_decode:  fragment — labelDecodeSql('risk_horizon', 'p.horizon')
--   side_decode:     fragment — labelDecodeSql('risk_side', 'p.side')
--   target_decode:   fragment — labelDecodeSql('risk_target', 'p.target')
    SELECT DISTINCT ON (p.code, p.risk_type, p.risk_sub_type,
                        p.target, p.horizon)
           p.risk_type,
           p.risk_sub_type,
           {{sub_type_decode}} AS risk_sub_type_label,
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
    FROM analysis_signals.risk_performance p
    WHERE p.sec_type = {{sec_type}}::smallint
      AND p.code = ANY({{codes}}::text[])
      AND p.date = (
            SELECT MAX(q.date) FROM analysis_signals.risk_performance q
            WHERE q.sec_type = p.sec_type
              AND q.code = p.code
              AND q.risk_type = p.risk_type
              AND q.target = p.target)
    ORDER BY p.code, p.risk_type, p.risk_sub_type, p.target,
             p.horizon, p.date DESC
