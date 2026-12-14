-- Macro analytics pipeline (analysis.macro_analytics) — the index daily
-- bars of the run's code scope: open / high / low / close and the
-- is_ohl_estimated flag behind the real-open filter of the overnight
-- pass-through table (macro_overnight_passthrough), and the equity leg of
-- the policy events (macro_policy_events).
-- args:
--   codes — text[] — the run's index code scope
    SELECT b.code,
           extract(epoch from b.date)::float8 AS date_epoch,
           b.open::float8  AS open,
           b.high::float8  AS high,
           b.low::float8   AS low,
           b.close::float8 AS close,
           b.is_ohl_estimated
    FROM stats.index_basic_stats b
    WHERE b.code = ANY({{codes}}::text[])
    ORDER BY b.code, b.date
