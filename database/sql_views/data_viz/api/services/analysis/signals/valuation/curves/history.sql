-- Valuation CURVES substrate — one security's series of ONE valuation
-- type: the raw level + the own-history trailing rank per date, oldest
-- first. EVERY RULE under the type reads its valuation curve off these
-- rows (the rule document's curve.source names the column: value = the
-- level rule's curve, pct_rank = a rank rule's) — the curves service
-- builds one curve per rule.
-- Serves GET /api/analysis/signals/valuation/curves
-- args:
--   sec_type:       value smallint — static.label_dim 'sec_type' code
--   codes:           value text[] — the security's STORED code forms (a
--                    stock's bare pick = its suffix variants; etf / index /
--                    industry / debt keys are one form)
--   valuation_type: value smallint — static.label_dim 'valuation_type' code
    SELECT v.date,
           v.value,
           v.pct_rank
    FROM analysis_signals.valuation v
    WHERE v.sec_type = {{sec_type}}::smallint
      AND v.code = ANY({{codes}}::text[])
      AND v.valuation_type = {{valuation_type}}::smallint
    ORDER BY v.date
