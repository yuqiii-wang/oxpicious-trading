-- ============================================================================
--  Knowledge-graph seed — namespace 0 (DB semantics): the HOLIDAY /
--  WEEKEND STUDY chain (analysis.holiday_study, weekly). Conventions:
--  .agents/skills/kg-db-semantics. DDL: kg_entities.sql + kg_edges.sql.
--
--  Idempotent — edges insert only when the (relation, sub_relation,
--  entity_ids) triple is absent, members resolved BY NAME. The table
--  payloads live in the tables' own database/sql/ DDL banners (corpus
--  rule db_semantics_tables — analysis.holiday_events /
--  analysis.holiday_days / analysis.holiday_study_days); the read-side
--  templates' reads_from edges come from the sql_view_semantics rule.
--
--  Grounding (every edge cites the code / SQL that writes it):
--    analysis/holiday_study/calendar.py (MarketCalendar.day_rows) —
--      each session's holiday_days row takes its position from the
--      holiday_events rows: to_start / from_start = an event's
--      start_date, to_kind / to_name / from_kind / from_name = that
--      event's kind / name, the offsets counted through its eve / since
--      its end.
--    analysis/holiday_study/config.py (SEC_TYPE_SOURCES) +
--    database/sql_views/analysis/holiday_study/cross_section_daily.sql
--    and turnover_daily.sql — the per-session cross-section reads the
--      sec_type's bars table (index: stats.index_basic_stats.change_pct,
--      stock: stats.stock_basic_stats.pct_change, etf:
--      stats.etf_basic_stats.pct_change) and the sec_type's trading
--      amount table (index: stats.index_basic_stats.trading_amount,
--      stock: stats.stock_liquidity_margin, etf:
--      stats.etf_liquidity_margin). The two source tables ride the
--      templates as FRAGMENT args, so the parsing rule cannot see them —
--      they are seeded here.
--    database/sql_views/data_viz/api/services/analysis/holiday/study/
--    profile.sql / events.sql / sessions.sql — every read joins the
--      per-session study onto the session context on the date alone
--      (JOIN analysis.holiday_days d ON d.date = s.date): the study
--      table's date is anchored by the calendar's session axis (the
--      debt tables → stats.debt_calendar precedent).
--    The published calendar itself
--    (database/sql/static/holiday_calendar/cn.json via
--    _common._holidays_and_weekdays) is a file, not a table — no edge.
-- ============================================================================

INSERT INTO llm.kg_edges (namespace, relation, sub_relation, entity_ids)
SELECT 0, e.relation, e.sub_relation, ARRAY[a.entity_id, b.entity_id]::BIGINT[]
FROM (VALUES
    -- the session context is derived from the closures
    ('analysis.holiday_days',        'analysis.holiday_events',      'computed_from', 'for_next_and_previous_closure'),
    -- the per-session study sits on the calendar's session axis
    ('analysis.holiday_study_days',  'analysis.holiday_days',        'anchored_by',   'for_date'),
    -- its cross-section: each sec_type's daily returns
    ('analysis.holiday_study_days',  'stats.index_basic_stats',      'computed_from', 'for_daily_return'),
    ('analysis.holiday_study_days',  'stats.stock_basic_stats',      'computed_from', 'for_daily_return'),
    ('analysis.holiday_study_days',  'stats.etf_basic_stats',        'computed_from', 'for_daily_return'),
    -- … and each sec_type's trading amount (the turnover gauges)
    ('analysis.holiday_study_days',  'stats.index_basic_stats',      'computed_from', 'for_trading_amount'),
    ('analysis.holiday_study_days',  'stats.stock_liquidity_margin', 'computed_from', 'for_trading_amount'),
    ('analysis.holiday_study_days',  'stats.etf_liquidity_margin',   'computed_from', 'for_trading_amount')
) AS e(subject, object, relation, sub_relation)
JOIN llm.kg_entities a ON a.namespace = 0 AND a.name = e.subject
JOIN llm.kg_entities b ON b.namespace = 0 AND b.name = e.object
WHERE NOT EXISTS (
    SELECT 1 FROM llm.kg_edges x
    WHERE x.namespace = 0
      AND x.relation  = e.relation
      AND x.sub_relation IS NOT DISTINCT FROM e.sub_relation
      AND x.entity_ids = ARRAY[a.entity_id, b.entity_id]::BIGINT[]
);
