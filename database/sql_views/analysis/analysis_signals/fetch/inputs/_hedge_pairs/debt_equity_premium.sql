-- The hedge_pairs DEBT mode's EQUITY-BOND PREMIUM readings — each debt
-- pair's index carries the event-day premium as CONTEXT (the 股债性价比
-- of analysis.debt_equity_premium: erp = 100/PE − cb_10y, its rolling
-- 3-year z and expanding percentile). Built nightly by
-- analysis.debt_analytics for the broad-market flagships with PE (the
-- orchestration runs it before analysis_signals). A date the index has
-- no premium row simply carries no context.
-- args:
--   codes: value text[] — the debt universe's equity legs
        SELECT code,
               extract(epoch from date)::float8 AS date,
               erp::float8             AS erp,
               erp_z_756::float8       AS erp_z,
               erp_pct_rank::float8    AS erp_pct
        FROM analysis.debt_equity_premium
        WHERE code = ANY({{codes}}::text[])
        ORDER BY code, date ASC
