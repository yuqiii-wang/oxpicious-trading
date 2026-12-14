-- Settled sessions — every (underlying_code, date) holding at least one
-- contract with a settlement price (stats.options_settlement.settle > 0).
-- The write gate of analysis.options (_settled_session_filter): a session
-- is written only once it has settled. An exchange's freshly listed
-- session carries terms / strike / OI before its EOD data lands (SSE's
-- listing-only rows: OI off the pre-close estimator, no settle, no
-- greeks), and analysis rows are written by missing pair — never
-- rewritten — so such a session waits here until the builder refreshes it.
-- args: (none)
    SELECT DISTINCT t.underlying_code, t.date
    FROM stats.options_terms t
    JOIN stats.options_settlement s
      ON s.date = t.date AND s.contract_code = t.contract_code
    WHERE s.settle > 0
