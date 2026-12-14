-- Valuation pipeline (analysis/valuation) — the equity scopes' PE-ratio
-- source: analysis.pe_ratio rows for one sec_type's code scope (the
-- pipeline's admission is exactly these rows — a ratio row needs BOTH
-- legs' strictly-positive PE on the date, so the benchmark's own weekly
-- CSIndex cadence gaps the series by construction). The substrate
-- IMPORTS the ratio verbatim (never re-derives it from the PE legs).
-- Full history per run; the rank kernel needs the whole trailing
-- context.
-- args:
--   sec_type: value smallint — the analysis.pe_ratio sec_type code
--   codes: value text[] — the run's PASSED code scope
    SELECT p.code,
           extract(epoch from p.date)::float8 AS date_epoch,
           p.pe_ratio::float8                 AS pe_ratio
    FROM analysis.pe_ratio p
    WHERE p.sec_type = {{sec_type}}
      AND p.code = ANY({{codes}}::text[])
    ORDER BY p.code, p.date
