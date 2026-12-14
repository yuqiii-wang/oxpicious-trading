-- Valuation RULES — the GENERAL rule rows and the security's OWN rows,
-- EVERY valuation type, for one (sec_type, code): the rule layer of the
-- Valuation page's rules panel + chart (analysis_signals.valuation_rules, the
-- analysis.analysis_signals.valuation pipeline's rules step). A rule is a
-- (valuation_type, valuation_sub_type) pair; the general row (code =
-- '*') carries the rule DOCUMENT (it names the rule's valuation curve)
-- and its params; a per-code row carries the security's own params only
-- (rules IS NULL — the performance evaluation's write). The service
-- merges each pair into the effective rule. Each row also carries the
-- security's CURVE_LAST_DATE for its rule (analysis_signals.valuation's newest
-- date of that valuation type; NULL = no curve yet): the page's type
-- pick lands on the first type whose curve this security carries — a
-- structurally empty type (the treasury curve has no spread to itself)
-- is never the landing view.
-- Serves GET /api/analysis/signals/valuation/rules
-- args:
--   sec_type:        value smallint — static.label_dim 'sec_type' code
--   codes:           value text[] — the security's STORED code forms (a
--                    stock's bare pick = its suffix variants; etf / index /
--                    industry / debt keys are one form)
--   type_decode:     fragment — labelDecodeSql('valuation_type', 'r.valuation_type')
--   sub_type_decode: fragment — labelDecodeSql('valuation_sub_type', 'r.valuation_sub_type')
    SELECT r.valuation_type,
           {{type_decode}} AS valuation_type_label,
           r.valuation_sub_type,
           {{sub_type_decode}} AS valuation_sub_type_label,
           (r.code = '*')        AS is_general,
           r.rule_entry,
           r.rules,
           r.params,
           r.updated_at,
           (SELECT MAX(v.date)
            FROM analysis_signals.valuation v
            WHERE v.code = ANY({{codes}}::text[])
              AND v.sec_type = r.sec_type
              AND v.valuation_type = r.valuation_type) AS curve_last_date
    FROM analysis_signals.valuation_rules r
    WHERE r.sec_type = {{sec_type}}::smallint
      AND (r.code = '*' OR r.code = ANY({{codes}}::text[]))
    ORDER BY r.valuation_type, r.valuation_sub_type, is_general
