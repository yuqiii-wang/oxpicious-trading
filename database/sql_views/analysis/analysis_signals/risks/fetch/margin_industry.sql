-- Risks pipeline (analysis/analysis_signals/risks) — INDUSTRY scope's
-- margin financing balance source (融资余额, yuan): analysis.margin_
-- industry_stats' per-member-NORMALIZED STOCK balance (the stock *_norm
-- side alone — 2026-12-12, user-directed "for industry, let use stock
-- margin, not etf": the industry curve reads its STOCK margin members
-- only, the ETF side stays out; margin's OTHER scope, the venues'
-- official totals, rides margin_exchange.sql).
-- THE PURE CURVE + the member-change flag (2026-12-12, user-directed
-- "use ema6 margin rather than pure margin"): the EMA6 the step folds
-- rides the Margin Trends page's ema6 construction (industry_series_
-- ema.sql) — the recursion runs over the STABLE rows only, so this
-- view passes every date's curve plus the member-change marker:
--   curve      NULLIF(stock_margin_balance_norm, 0) — NULL (NaN to the
--              step) on a null normalized stock day, excluded there
--              too;
--   member_ch. = the STOCK side's member count (ROUND(stock balance /
--              stock norm), the SAME detection shape as the page's
--              industry views) differs from the previous date's — the
--              curve reads stock members only now, so an ETF-side
--              membership change no longer breaks it — LAG NULL on the
--              history head COALESCEs to "unchanged" so the first row
--              always seeds. member_changed::int = 0/1 (no nullable
--              boolean in the frame — cudf-dtypes).
-- The step (MarginRiskStep) masks member-change + null-curve dates to
-- NaN, EMAs the rest (the jump never blends into the average) and
-- emits NO row for the excluded dates.
-- Executed by analysis/analysis_signals/risks/fetch.py.
-- args:
--   codes: value text[] — the run's PASSED code scope (industry_ids)
WITH mcurve AS MATERIALIZED (
    SELECT s.industry_id,
           s.date,
           NULLIF(s.stock_margin_balance_norm, 0)::float8
               AS margin_balance,
           COALESCE(ROUND(s.stock_margin_balance
                          / NULLIF(s.stock_margin_balance_norm, 0)), 0)::int
               AS stock_members
    FROM analysis.margin_industry_stats s
    WHERE s.industry_id = ANY({{codes}}::text[])
)
SELECT m.industry_id AS code,
       extract(epoch FROM m.date)::float8 AS date_epoch,
       m.margin_balance,
       (NOT COALESCE(m.stock_members
                     = LAG(m.stock_members) OVER (PARTITION BY m.industry_id
                                                  ORDER BY m.date), TRUE))::int
           AS member_changed
FROM mcurve m
ORDER BY m.industry_id, m.date
