-- ============================================================================
--  Knowledge-graph seed — namespace 0 (DB semantics): the US macro chain
--  (stats.us_macro_identity + the US Treasury curve + the US equity index
--  bars + the US overnight rates + the date-grain reconstruct views).
--  Conventions: .agents/skills/kg-db-semantics. DDL: kg_entities.sql +
--  kg_edges.sql.
--
--  Idempotent — entities upsert on uq_kg_entities_ns_type_name; edges
--  insert only when the (relation, sub_relation, entity_ids) triple is
--  absent. Table payloads live in the tables' own database/sql/ DDL
--  banners (corpus rule db_semantics_tables); this seed keeps the view
--  entities + the edge INSERTs, resolving members BY NAME.
-- ============================================================================

INSERT INTO llm.kg_entities (namespace, name, entity_type, tags, description) VALUES
    (0, 'stats.v_us_treasury_daily', 'view', ARRAY['us treasury', '美债', 'yield curve', '收益率曲线', 'term spread', '期限利差', 'us macro', '美国宏观'],
     'Each US business day''s US Treasury par yield curve — tenors 1m through 30y plus the 2s10s and 3m10s term spreads in one row.')
ON CONFLICT (namespace, entity_type, name) DO UPDATE
    SET description = EXCLUDED.description,
        tags        = EXCLUDED.tags;

INSERT INTO llm.kg_entities (namespace, name, entity_type, tags, description) VALUES
    (0, 'stats.v_us_short_rate_daily', 'view', ARRAY['SOFR', 'IORB', 'overnight rate', '隔夜利率', 'repo', '回购', 'policy rate', '政策利率', 'us macro', '美国宏观'],
     'Each US business day''s US overnight rates — SOFR with its percentiles and volume beside the IORB administered rate and the derived SOFR−IORB spread in one row.')
ON CONFLICT (namespace, entity_type, name) DO UPDATE
    SET description = EXCLUDED.description,
        tags        = EXCLUDED.tags;

INSERT INTO llm.kg_edges (namespace, relation, sub_relation, entity_ids)
SELECT 0, e.relation, e.sub_relation, ARRAY[a.entity_id, b.entity_id]::BIGINT[]
FROM (VALUES
    -- US macro sub-tables FK us_macro_identity on date
    ('stats.us_treasury', 'stats.us_macro_identity', 'anchored_by',   'for_date'),
    ('stats.us_index',    'stats.us_macro_identity', 'anchored_by',   'for_date'),
    ('stats.us_short_rate', 'stats.us_macro_identity', 'anchored_by', 'for_date'),
    -- v_us_treasury_daily joins the US chain per date
    ('stats.v_us_treasury_daily', 'stats.us_macro_identity', 'computed_from', 'for_identity'),
    ('stats.v_us_treasury_daily', 'stats.us_treasury',       'computed_from', 'for_treasury_yield'),
    -- v_us_short_rate_daily joins the US overnight-rate chain per date
    ('stats.v_us_short_rate_daily', 'stats.us_macro_identity', 'computed_from', 'for_identity'),
    ('stats.v_us_short_rate_daily', 'stats.us_short_rate',     'computed_from', 'for_short_rate')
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
