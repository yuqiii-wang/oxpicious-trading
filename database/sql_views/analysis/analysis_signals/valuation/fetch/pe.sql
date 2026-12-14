-- Valuation pipeline (analysis/valuation) — the equity scopes' PE source:
-- analysis.pe rows for one sec_type's code scope (the pipeline's admission
-- is exactly these rows — a code with no positive PE produces no
-- valuation row). Full history per run; the rank kernel needs the whole
-- trailing context.
-- args:
--   sec_type: value smallint — the analysis.pe sec_type code
--   codes: value text[] — the run's PASSED code scope
    SELECT p.code,
           extract(epoch from p.date)::float8 AS date_epoch,
           p.pe::float8                       AS pe
    FROM analysis.pe p
    WHERE p.sec_type = {{sec_type}}
      AND p.code = ANY({{codes}}::text[])
    ORDER BY p.code, p.date
