-- Custom RULES — one security's rule CELLS (the Short-Term Movs cell
-- grammar: one row per sub type x trend x pooled regime x action, both
-- actions) plus the FRESHNESS PAIR the page's ad-hoc run button reads:
--   last_date        — the security's newest custom_rules rewrite date
--                      (MAX(created_at)::date; the nightly rewrites the
--                      whole scope, so this is the data's currency — the
--                      EVENTS are sparse by design and never a freshness
--                      signal),
--   source_last_date — the code's newest bar date on the sec_type's own
--                      base stats table.
-- Serves GET /api/analysis/signals/custom/rules
-- args:
--   sec_type:        value smallint — static.label_dim 'sec_type' code
--   codes:           value text[] — the security's STORED code forms
--   source_table:    fragment — the sec_type's base bars table
--   type_decode:     fragment — labelDecodeSql('signal_type', 'r.signal_type')
--   sub_type_decode: fragment — labelDecodeSql('signal_sub_type', 'r.signal_sub_type')
--   trend_decode:    fragment — labelDecodeSql('trend', 'r.trend')
--   regime_decode:   fragment — labelDecodeSql('regime', 'r.regime_state')
--   action_decode:   fragment — labelDecodeSql('action', 'r.action')
WITH frontier AS (
    SELECT MAX(b.date) AS source_last_date
    FROM {{source_table}} b
    WHERE b.code = ANY({{codes}}::text[])
      AND b.close IS NOT NULL
)
SELECT r.signal_type,
       {{type_decode}} AS signal_type_label,
       r.signal_sub_type,
       {{sub_type_decode}} AS signal_sub_type_label,
       r.trend,
       {{trend_decode}} AS trend_label,
       r.regime_state,
       {{regime_decode}} AS regime_state_label,
       r.action,
       {{action_decode}} AS action_label,
       r.is_valid,
       r.rule_entry,
       r.rule_params,
       r.created_at,
       (SELECT MAX(r2.created_at)::date
        FROM analysis_signals.custom_rules r2
        WHERE r2.code = ANY({{codes}}::text[])
          AND r2.sec_type = r.sec_type
          AND r2.signal_type = r.signal_type) AS last_date,
       f.source_last_date
FROM analysis_signals.custom_rules r
CROSS JOIN frontier f
WHERE r.sec_type = {{sec_type}}::smallint
  AND r.signal_type = 20
  AND r.code = ANY({{codes}}::text[])
ORDER BY r.signal_sub_type, r.trend, r.action
