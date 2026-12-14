-- Risks pipeline (analysis/analysis_signals/risks) — the INDUSTRY
-- scope's data-defined margin universe: every industry_id holding at
-- least one positive per-member-NORMALIZED stock+ETF margin balance
-- row in analysis.margin_industry_stats (the fetch view's own
-- admission; industry has no CodeScope base-stats table and no
-- importance ranks, so the pipeline's admission is its own source —
-- valuation's fetch_pe_universe precedent).
-- Executed by analysis/analysis_signals/risks/fetch.py.
-- args: none
    SELECT DISTINCT s.industry_id AS code
    FROM analysis.margin_industry_stats s
    WHERE COALESCE(s.stock_margin_balance_norm, 0)
          + COALESCE(s.etf_margin_balance_norm, 0) > 0
    ORDER BY s.industry_id
