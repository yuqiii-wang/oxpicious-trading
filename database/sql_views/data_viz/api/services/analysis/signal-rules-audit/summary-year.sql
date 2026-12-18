-- serves: GET /api/analysis/signals-audit/summary?period=<year>
-- The per-family census rows for ONE calendar-year period (the audit
-- page's family table; the overlap heatmap's axis universe), beside
-- each side's MEAN CONFIDENCE over the period's events (the bp the
-- tier priced the side at — the buy side systematically carries more).
-- The CUSTOM family (signal_type 20) rides its own confidence arm
-- (analysis_signals.custom_signals — 2026-12-16 audit widening).
-- args:
--   sec_type: value smallint — the audit's security scope (0=etf 1=index 2=stock)
--   period: value int — the calendar year
--   signal_type_decode: fragment — labelDecodeSql("signal_type", "t.signal_type")
WITH side_conf AS (
    SELECT h.signal_type,
           avg(h.confidence) FILTER (WHERE h.action = 0)::float8 AS conf_buy_bp,
           avg(h.confidence) FILTER (WHERE h.action = 1)::float8 AS conf_sell_bp
    FROM analysis_signals.history_signals h
    WHERE h.sec_type = {{sec_type}}::smallint
      AND h.is_in_portfolio = FALSE
      AND h.confidence >= 0
      AND h.action IN (0, 1)
      AND h.date >= make_date({{period}}::int, 1, 1)
      AND h.date < make_date({{period}}::int + 1, 1, 1)
    GROUP BY h.signal_type
),
side_conf_custom AS (
    SELECT 20::smallint AS signal_type,
           avg(c.confidence) FILTER (WHERE c.action = 0)::float8 AS conf_buy_bp,
           avg(c.confidence) FILTER (WHERE c.action = 1)::float8 AS conf_sell_bp
    FROM analysis_signals.custom_signals c
    WHERE c.sec_type = {{sec_type}}::smallint
      AND c.confidence >= 0
      AND c.action IN (0, 1)
      AND c.date >= make_date({{period}}::int, 1, 1)
      AND c.date < make_date({{period}}::int + 1, 1, 1)
)
SELECT t.period,
       t.period_start,
       t.period_end,
       t.signal_type,
       {{signal_type_decode}}      AS signal_type_label,
       t.n_events,
       t.n_buy,
       t.n_sell,
       t.n_codes,
       t.n_days,
       t.signal_universe,
       t.first_date,
       t.last_date,
       sc.conf_buy_bp,
       sc.conf_sell_bp
FROM analysis_signals.signal_type_audit t
LEFT JOIN (
    SELECT signal_type, conf_buy_bp, conf_sell_bp FROM side_conf
    UNION ALL
    SELECT signal_type, conf_buy_bp, conf_sell_bp FROM side_conf_custom
) sc ON sc.signal_type = t.signal_type
WHERE t.sec_type = {{sec_type}}::smallint
  AND t.period = {{period}}::int
ORDER BY t.n_events DESC, t.signal_type
