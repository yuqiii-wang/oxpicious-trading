-- Risk PERFORMANCE — the LATEST date's run: each (rule, target,
-- horizon)'s forecast as of the security's newest MONTH END, every
-- risk type (analysis_signals.risk_performance).
-- Serves GET /api/analysis/signals/risks/rules (the per-rule evidence)
-- The per-group latest date is ONE window pass over the code's PK slice
-- (MAX(date) OVER the group keys), not the correlated MAX SubPlan the
-- old shape ran once per candidate row (5,976 loops x 2.4k-entry scans
-- = 221k heap fetches / 1.1s; the window form is one scan, ~3ms).
-- The group filter (date = group max) runs BEFORE the DISTINCT ON dedup
-- — a plain per-horizon DISTINCT ON shortcut would be semantically wrong.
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
    FROM (
        SELECT q.*,
               MAX(q.date) OVER (PARTITION BY q.code, q.sec_type,
                                 q.risk_type, q.target) AS grp_max_date
        FROM analysis_signals.risk_performance q
        WHERE q.sec_type = {{sec_type}}::smallint
          AND q.code = ANY({{codes}}::text[])
    ) p
    WHERE p.date = p.grp_max_date
    ORDER BY p.code, p.risk_type, p.risk_sub_type, p.target,
             p.horizon, p.date DESC
