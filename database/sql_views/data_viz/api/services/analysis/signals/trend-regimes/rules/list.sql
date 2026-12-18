-- Trends & Regimes RULES — the GENERAL rule rows and the security's OWN
-- rows, EVERY trend-regime type, for one (sec_type, code): the rule layer
-- of the Trends & Regimes page's rules panel + chart
-- (analysis_signals.trend_regimes_rules, the
-- analysis.analysis_signals.trend_regimes pipeline's rules step). A rule
-- is a (trend_regime_type, trend_regime_sub_type) pair; the general row
-- (code = '*') carries the rule DOCUMENT (it names the rule's UNDERLYING
-- — the existing store the page displays — and the day states it takes)
-- and its params; a per-code row would carry the security's own params
-- only (rules IS NULL — no writer exists). The service merges each pair
-- into the effective rule and attaches the evidence read off the
-- underlying's stored day rows (the series views — nothing computed).
-- Serves GET /api/analysis/signals/trend-regimes/rules
-- args:
--   sec_type:        value smallint — static.label_dim 'sec_type' code
--   codes:           value text[] — the security's STORED code forms (a
--                    stock's bare pick = its suffix variants; etf / index /
--                    industry keys are one form)
--   type_decode:     fragment — labelDecodeSql('trend_regime_type', 'r.trend_regime_type')
--   sub_type_decode: fragment — labelDecodeSql('trend_regime_sub_type', 'r.trend_regime_sub_type')
    SELECT r.trend_regime_type,
           {{type_decode}} AS trend_regime_type_label,
           r.trend_regime_sub_type,
           {{sub_type_decode}} AS trend_regime_sub_type_label,
           (r.code = '*')        AS is_general,
           r.rule_entry,
           r.rules,
           r.params,
           r.updated_at
    FROM analysis_signals.trend_regimes_rules r
    WHERE r.sec_type = {{sec_type}}::smallint
      AND (r.code = '*' OR r.code = ANY({{codes}}::text[]))
    ORDER BY r.trend_regime_type, r.trend_regime_sub_type, is_general
