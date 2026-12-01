-- Debt analytics pipeline (analysis/debt_analytics) — the indices'
-- daily PE from analysis.pe (sec_type = index), positive values only (a
-- missing / non-positive PE has no earnings yield). Feeds the
-- equity-premium table (debt_equity_premium).
-- args:
--   codes: value text[] — the run's code scope, the PASSED --codes value
--          (every index code on the nightly run; the one code on an
--          on-demand --code run)
--   sec_type: value smallint — the 'sec_type' label code for index
    SELECT p.code,
           extract(epoch from p.date)::float8 AS date_epoch,
           p.pe::float8                     AS pe
    FROM analysis.pe p
    WHERE p.sec_type = {{sec_type}}
      AND p.code = ANY({{codes}}::text[])
      AND p.pe > 0
    ORDER BY p.code, p.date
