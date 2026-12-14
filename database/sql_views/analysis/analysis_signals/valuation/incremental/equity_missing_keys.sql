-- Valuation pipeline (analysis/analysis_signals/valuation) — the EQUITY scopes' missing
-- (code, date) keys for one valuation type: every SOURCE row of that
-- type the target table holds NO valuation row for — the source is
-- analysis.pe for valuation type 0 (pe), analysis.pe_ratio for type
-- 3 (pe_ratio; a ratio row needs the benchmark leg too, so its source
-- keys are its own rows, never the PE rows) and the pe ⋈ treasury INNER
-- JOIN for type 4 (equity_bond_premium — a row exists where BOTH the PE
-- and the risk-free leg publish; the join IS its source, the treasury
-- leg gating the curve's start). Per-key exact detection —
-- a never-built code lands its whole history, a staggered late source
-- row lands with the next pass, and an interior hole (a backdated
-- source row that arrived after newer dates were built) is found like
-- any other missing key. A row exists wherever the LEVEL is defined
-- (the trailing rank may be NULL inside the warm-up head), so target
-- keys == source keys is the steady state.
-- Executed by analysis/analysis_signals/valuation/incremental.py.
-- args:
--   sec_type:       value smallint
--   valuation_type: value smallint — 0 pe (source analysis.pe) /
--                   3 pe_ratio (source analysis.pe_ratio) /
--                   4 equity_bond_premium (source pe ⋈ treasury)
--   codes:          value text[] — the run's PASSED code scope
--   benchmark:      fragment — the risk-free leg's column name
--                   (t.{{benchmark}}; config ERP_TREASURY_COL)
    SELECT p.code,
           extract(epoch from p.date)::float8 AS date_epoch
    FROM (
        SELECT s.code, s.date
        FROM analysis.pe s
        WHERE s.sec_type = {{sec_type}}
          AND s.code = ANY({{codes}}::text[])
          AND {{valuation_type}}::smallint = 0
        UNION ALL
        SELECT s.code, s.date
        FROM analysis.pe_ratio s
        WHERE s.sec_type = {{sec_type}}
          AND s.code = ANY({{codes}}::text[])
          AND {{valuation_type}}::smallint = 3
        UNION ALL
        SELECT s.code, s.date
        FROM analysis.pe s
        JOIN stats.debt_treasury t ON t.date = s.date
        WHERE s.sec_type = {{sec_type}}
          AND s.code = ANY({{codes}}::text[])
          AND s.pe IS NOT NULL
          AND t.{{benchmark}} IS NOT NULL
          AND {{valuation_type}}::smallint = 4
    ) p
    WHERE NOT EXISTS (
        SELECT 1 FROM analysis_signals.valuation v
        WHERE v.sec_type = {{sec_type}}
          AND v.code     = p.code
          AND v.date     = p.date
          AND v.valuation_type = {{valuation_type}})
    ORDER BY p.code, p.date
