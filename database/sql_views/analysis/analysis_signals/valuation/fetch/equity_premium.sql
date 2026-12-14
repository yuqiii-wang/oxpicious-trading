-- Valuation pipeline (analysis/valuation) — the equity scopes'
-- equity-bond premium SOURCE (valuation type 4 equity_bond_premium,
-- 股债性价比, 2026-12-07): the INNER JOIN of analysis.pe with the
-- risk-free leg (config ERP_TREASURY_COL — the debt-analytics
-- equity-premium step's benchmark column of stats.debt_treasury, the
-- 10Y CGB yield). One row per date BOTH legs publish — the join IS the
-- metric's admission (the treasury leg gates the curve's start, like
-- pe_ratio's benchmark leg); the step computes 100/pe − <benchmark> in
-- bp and ranks it with the equity trailing window.
-- args:
--   sec_type:  value smallint — the analysis.pe sec_type code
--   codes:     value text[] — the run's PASSED code scope
--   benchmark: fragment — the risk-free leg's column name (t.{{benchmark}})
    SELECT p.code,
           extract(epoch from p.date)::float8 AS date_epoch,
           p.pe::float8                       AS pe,
           t.{{benchmark}}::float8            AS {{benchmark}}
    FROM analysis.pe p
    JOIN stats.debt_treasury t ON t.date = p.date
    WHERE p.sec_type = {{sec_type}}
      AND p.code = ANY({{codes}}::text[])
      AND p.pe IS NOT NULL
      AND t.{{benchmark}} IS NOT NULL
    ORDER BY p.code, p.date
