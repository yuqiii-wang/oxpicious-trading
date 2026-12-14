-- Risks pipeline (analysis/analysis_signals/risks) — EXCHANGE scope's
-- margin financing balance source (融资余额, yuan): the venue's
-- OFFICIAL market-wide total, analysis.exchange_margin_summary's
-- rz_balance (2026-12-12, user-directed "for analysis signals risk
-- margin, only industry and exchange are included, remove other
-- scopes"; the exchange attribution of the Margin Trends page — the
-- venue-published 汇总 that covers securities absent from the public
-- detail export, NOT derivable from the per-security rows).
-- THE PURE CURVE + the member-change flag column, the same frame shape
-- as margin_industry.sql so MarginRiskStep consumes both verbatim:
--   curve      NULLIF(COALESCE(rz_balance, 0), 0) — NULL (NaN to the
--              step) on a null-curve day (a missing/empty summary
--              export), excluded there too;
--   member_ch. ALWAYS 0 — the venue totals carry NO
--              contributing-membership (no member count to diff), so
--              the step's stable filter is the non-null curve alone,
--              exactly the Margin Trends exchange EMA6 walk
--              (exchange_series_ema.sql: the recursion steps the
--              non-null curve dates only).
-- Executed by analysis/analysis_signals/risks/fetch.py.
-- args:
--   codes: value text[] — the run's PASSED code scope ('SS' | 'SZ')
SELECT e.exchange AS code,
       extract(epoch FROM e.date)::float8 AS date_epoch,
       NULLIF(COALESCE(e.rz_balance, 0), 0)::float8 AS margin_balance,
       0::int AS member_changed
FROM analysis.exchange_margin_summary e
WHERE e.exchange = ANY({{codes}}::text[])
ORDER BY e.exchange, e.date
