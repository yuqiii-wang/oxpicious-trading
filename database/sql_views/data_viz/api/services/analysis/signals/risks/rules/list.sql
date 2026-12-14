-- Risk RULES — the GENERAL rule rows and the security's OWN rows,
-- EVERY risk type, for one (sec_type, code): the rule layer of the
-- Signals Risks page's rules panel + chart (analysis_signals.risk_rules).
-- Each row also carries the security's CURVE_LAST_DATE
-- (analysis_signals.risk's newest date of that RULE's (risk_type,
-- risk_sub_type) curve — the curve grain IS the rule grain,
-- 2026-12-12; NULL = no curve yet) so the page's type pick lands on
-- the first type carrying a curve.
-- Serves GET /api/analysis/signals/risks/rules
-- args:
--   sec_type:        value smallint — static.label_dim 'sec_type' code
--   codes:           value text[] — the security's STORED code forms
--   type_decode:     fragment — labelDecodeSql('risk_type', 'r.risk_type')
--   sub_type_decode: fragment — labelDecodeSql('risk_sub_type', 'r.risk_sub_type')
    SELECT r.risk_type,
           {{type_decode}} AS risk_type_label,
           r.risk_sub_type,
           {{sub_type_decode}} AS risk_sub_type_label,
           (r.code = '*')        AS is_general,
           r.rule_entry,
           r.rules,
           r.params,
           r.updated_at,
           (SELECT MAX(v.date)
            FROM analysis_signals.risk v
            WHERE v.code = ANY({{codes}}::text[])
              AND v.sec_type = r.sec_type
              AND v.risk_type = r.risk_type
              AND v.risk_sub_type = r.risk_sub_type) AS curve_last_date
    FROM analysis_signals.risk_rules r
    WHERE r.sec_type = {{sec_type}}::smallint
      AND (r.code = '*' OR r.code = ANY({{codes}}::text[]))
    ORDER BY r.risk_type, r.risk_sub_type, is_general
