-- ============================================================================
--  Knowledge-graph seed — namespace 0 (DB semantics): the PBOC MONTHLY
--  STATISTICS chain — the family's date-grain VIEW. Conventions:
--  .agents/skills/kg-db-semantics. DDL: kg_entities.sql + kg_edges.sql.
--
--  Idempotent — the view entity upserts on uq_kg_entities_ns_type_name;
--  edges insert only when the (relation, sub_relation, entity_ids) triple
--  is absent. The table payloads live in the tables' own database/sql/
--  DDL banners (corpus rule db_semantics_tables — stats.pboc_monthly_
--  identity + the five statistics satellites, head tag `cn macro`);
--  this seed keeps the DB VIEW entity + the edge INSERTs, resolving
--  members BY NAME.
--
--  Grounding (every edge cites the SQL that writes it):
--    database/sql/stats/99_reconstruct_views.sql (view v_pboc_monthly)
--      — pboc_monthly_identity LEFT JOIN the five satellites on the
--        month-end date (the us_macro_identity precedent)
-- ============================================================================

INSERT INTO llm.kg_entities (namespace, name, entity_type, tags, description) VALUES
    (0, 'stats.v_pboc_monthly', 'view',
     ARRAY['cn macro', '中国宏观', 'pboc', '央行', 'monthly statistics', '月度统计', 'social financing', '社融', 'AFRE', 'money supply', '货币供应量', 'm2', 'm1', 'm0', 'credit', '信贷', 'official reserve assets', '官方储备', 'FX reserves', '外汇储备', 'gold reserves', '黄金储备', 'overseas holdings', '境外持有', 'month end', '月末'],
     'The PBoC''s monthly statistics as one row per calendar month-end — the social-financing increment and stock, money and credit (M0 / M1 / M2 with their year-on-year growth, deposits, domestic credit, net foreign assets), official reserve assets in USD and SDR, and the RMB assets held by overseas entities.')
ON CONFLICT (namespace, entity_type, name) DO UPDATE
    SET description = EXCLUDED.description,
        tags        = EXCLUDED.tags;

INSERT INTO llm.kg_edges (namespace, relation, sub_relation, entity_ids)
SELECT 0, e.relation, e.sub_relation, ARRAY[a.entity_id, b.entity_id]::BIGINT[]
FROM (VALUES
    -- v_pboc_monthly joins the statistics chain per month-end
    ('stats.v_pboc_monthly', 'stats.pboc_monthly_identity',       'computed_from', 'for_identity'),
    ('stats.v_pboc_monthly', 'stats.pboc_afre_flow',              'computed_from', 'for_afre_flow'),
    ('stats.v_pboc_monthly', 'stats.pboc_afre_stock',             'computed_from', 'for_afre_stock'),
    ('stats.v_pboc_monthly', 'stats.pboc_depository_corp_survey', 'computed_from', 'for_money_and_credit'),
    ('stats.v_pboc_monthly', 'stats.pboc_official_reserve',       'computed_from', 'for_reserve_assets'),
    ('stats.v_pboc_monthly', 'stats.pboc_overseas_rmb_assets',    'computed_from', 'for_overseas_holdings')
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
