-- Risk PERFORMANCE HISTORY — one security's DATED FORECAST runs of
-- ONE risk type, newest first (analysis_signals.risk_performance).
-- Serves GET /api/analysis/signals/risks/performance
-- args:
--   sec_type:        value smallint — static.label_dim 'sec_type' code
--   codes:           value text[] — the security's STORED code forms
--   risk_type:       value smallint — static.label_dim 'risk_type' code
--   sub_type_decode: fragment — labelDecodeSql('risk_sub_type', 'p.risk_sub_type')
--   horizon_decode:  fragment — labelDecodeSql('risk_horizon', 'p.horizon')
--   side_decode:     fragment — labelDecodeSql('risk_side', 'p.side')
--   target_decode:   fragment — labelDecodeSql('risk_target', 'p.target')
    SELECT p.date,
           p.risk_sub_type,
           {{sub_type_decode}} AS risk_sub_type_label,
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
    FROM analysis_signals.risk_performance p
    WHERE p.sec_type = {{sec_type}}::smallint
      AND p.code = ANY({{codes}}::text[])
      AND p.risk_type = {{risk_type}}::smallint
    ORDER BY p.date DESC, p.risk_sub_type, p.target, p.horizon
