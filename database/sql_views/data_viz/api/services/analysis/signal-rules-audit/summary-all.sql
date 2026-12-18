-- serves: GET /api/analysis/signals-audit/summary?period=all
-- The per-family census summed over ALL stored year periods (year
-- buckets are disjoint, so counts, universe and the date bounds
-- re-aggregate exactly; n_codes / n_days are NOT additive — they are
-- recomputed from the standalone trading population itself), beside
-- each side's MEAN CONFIDENCE over the whole history's events (the bp
-- the tier priced the side at — the buy side systematically carries
-- more).
-- args:
--   sec_type: value smallint — the audit's security scope (0=etf 1=index 2=stock)
--   signal_type_decode: fragment — labelDecodeSql("signal_type", "p.signal_type")
WITH per_type AS (
    SELECT p.signal_type,
           sum(p.n_events)::bigint           AS n_events,
           sum(p.n_buy)::bigint              AS n_buy,
           sum(p.n_sell)::bigint             AS n_sell,
           sum(p.signal_universe)::bigint    AS signal_universe,
           min(p.period_start)               AS period_start,
           max(p.period_end)                 AS period_end
    FROM analysis_signals.signal_type_audit p
    WHERE p.sec_type = {{sec_type}}::smallint
    GROUP BY p.signal_type
),
spread AS (
    SELECT h.signal_type,
           count(DISTINCT h.code)::int   AS n_codes,
           count(DISTINCT h.date)::int   AS n_days,
           min(h.date)                   AS first_date,
           max(h.date)                   AS last_date,
           avg(h.confidence) FILTER (WHERE h.action = 0)::float8 AS conf_buy_bp,
           avg(h.confidence) FILTER (WHERE h.action = 1)::float8 AS conf_sell_bp
    FROM analysis_signals.history_signals h
    WHERE h.sec_type = {{sec_type}}::smallint
      AND h.is_in_portfolio = FALSE
      AND h.confidence >= 0
      AND h.action IN (0, 1)
    GROUP BY h.signal_type
    UNION ALL
    -- the CUSTOM family rides its own arm (signal_type 20; the -150bp
    -- no-action marks stay out — 2026-12-16 audit widening)
    SELECT 20::smallint AS signal_type,
           count(DISTINCT c.code)::int   AS n_codes,
           count(DISTINCT c.date)::int   AS n_days,
           min(c.date)                   AS first_date,
           max(c.date)                   AS last_date,
           avg(c.confidence) FILTER (WHERE c.action = 0)::float8 AS conf_buy_bp,
           avg(c.confidence) FILTER (WHERE c.action = 1)::float8 AS conf_sell_bp
    FROM analysis_signals.custom_signals c
    WHERE c.sec_type = {{sec_type}}::smallint
      AND c.confidence >= 0
      AND c.action IN (0, 1)
)
SELECT p.period_start,
       p.period_end,
       p.signal_type,
       {{signal_type_decode}}      AS signal_type_label,
       p.n_events,
       p.n_buy,
       p.n_sell,
       s.n_codes,
       s.n_days,
       p.signal_universe,
       s.first_date,
       s.last_date,
       s.conf_buy_bp,
       s.conf_sell_bp
FROM per_type p
JOIN spread s ON s.signal_type = p.signal_type
ORDER BY p.n_events DESC, p.signal_type
