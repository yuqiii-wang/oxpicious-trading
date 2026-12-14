-- ============================================================================
--  Knowledge-graph seed — namespace 0 (DB semantics): the MACRO
--  CLASSIFICATION chain (stats.macro_classification routing the US +
--  Global + CN macro series to their backing stats tables) and the two
--  identity-shape VIEWS of the macro scope. Conventions:
--  .agents/skills/kg-db-semantics. DDL: kg_entities.sql + kg_edges.sql.
--
--  Idempotent — view entities upsert on uq_kg_entities_ns_type_name; edges
--  insert only when the (relation, sub_relation, entity_ids) triple is
--  absent. The table payloads live in the tables' own database/sql/ DDL
--  banners (corpus rule db_semantics_tables — stats.macro_classification
--  and the ten PBoC tables: the five date-grain policy tables + the five
--  month-end statistics tables); this seed keeps the DB VIEW entities +
--  the edge INSERTs, resolving members BY NAME.
--
--  Grounding (every edge cites the SQL that writes it):
--    database/sql/stats/macro_series_identity.sql
--      — v_macro_series_identity UNIONs macro_identity / us_index /
--        us_treasury-as-'ust' / us_short_rate-as-'sofr'/'iorb' /
--        v_cn_macro_series and LEFT JOINs macro_classification ON code
--    database/sql/stats/cn_macro_series.sql
--      — v_cn_macro_series derives one branch per series off the five
--        date-grain PBoC tables (code = the source column) and, since
--        2026-12-05, off the five month-end statistics tables
--        (pboc_afre_flow / pboc_afre_stock / pboc_depository_corp_survey
--        / pboc_official_reserve / pboc_overseas_rmb_assets)
-- ============================================================================

INSERT INTO llm.kg_entities (namespace, name, entity_type, tags, description) VALUES
    (0, 'stats.v_cn_macro_series', 'view',
     ARRAY['cn macro', '中国宏观', 'central bank', '央行', 'pboc', 'policy rate', '政策利率', 'omo', 'open market operations', '公开市场操作', 'reverse repo', '逆回购', 'outright repo', '买断式逆回购', 'mlf', '中期借贷便利', 'lpr', '贷款市场报价利率', 'liquidity', '流动性', 'social financing', '社融', 'AFRE', 'money supply', '货币供应量', 'm2', 'm1', 'credit', '信贷', 'reserves', '外汇储备', 'monthly statistics', '月度统计'],
     'Each CN macro series as one row per observation date — the PBoC''s administered rates (OMO 7-day and overnight, MLF, LPR), its open-market operation amounts (OMO, outright repo, MLF, the reverse-repo net injection and outstanding balance) and its monthly statistics (the social-financing flow and stock, M0 / M1 / M2 with their growth, credit, official reserve assets, overseas RMB holdings).')
ON CONFLICT (namespace, entity_type, name) DO UPDATE
    SET description = EXCLUDED.description,
        tags        = EXCLUDED.tags;

INSERT INTO llm.kg_entities (namespace, name, entity_type, tags, description) VALUES
    (0, 'stats.v_macro_series_identity', 'view',
     ARRAY['macro', '宏观', 'us macro', '美国宏观', 'global macro', '全球宏观', 'cn macro', '中国宏观', 'identity', '标识', 'reference', '参考'],
     'Which macro series (US, global and CN — commodities, crypto, US indices and rates, the PBoC''s policy rates, operations and monthly statistics) quoted on which day, with its display name — the shared identity of the macro analysis scope.')
ON CONFLICT (namespace, entity_type, name) DO UPDATE
    SET description = EXCLUDED.description,
        tags        = EXCLUDED.tags;

INSERT INTO llm.kg_edges (namespace, relation, sub_relation, entity_ids)
SELECT 0, e.relation, e.sub_relation, ARRAY[a.entity_id, b.entity_id]::BIGINT[]
FROM (VALUES
    -- the classification names each series and routes it to its rows
    ('stats.macro_identity',    'stats.macro_classification', 'joins_on', 'for_code'),
    ('stats.macro_basic_stats', 'stats.macro_classification', 'joins_on', 'for_code'),
    ('stats.us_index',          'stats.macro_classification', 'joins_on', 'for_code'),
    ('stats.us_treasury',       'stats.macro_classification', 'joins_on', 'for_code'),
    ('stats.us_short_rate',     'stats.macro_classification', 'joins_on', 'for_code'),
    ('stats.v_cn_macro_series', 'stats.macro_classification', 'joins_on', 'for_code'),
    -- the CN macro series view derives from the five PBoC policy tables
    ('stats.v_cn_macro_series', 'stats.debt_omo',           'computed_from', 'for_omo_rate_and_quantity'),
    ('stats.v_cn_macro_series', 'stats.debt_repo',          'computed_from', 'for_repo_lifecycle'),
    ('stats.v_cn_macro_series', 'stats.debt_outright_repo', 'computed_from', 'for_outright_repo_quantity'),
    ('stats.v_cn_macro_series', 'stats.debt_mlf',           'computed_from', 'for_mlf_rate_and_quantity'),
    ('stats.v_cn_macro_series', 'stats.debt_lpr',           'computed_from', 'for_lpr'),
    -- the CN macro series view derives from the five PBoC month-end
    -- statistics tables (the classified series of each)
    ('stats.v_cn_macro_series', 'stats.pboc_afre_flow',              'computed_from', 'for_afre_flow_series'),
    ('stats.v_cn_macro_series', 'stats.pboc_afre_stock',             'computed_from', 'for_afre_stock_series'),
    ('stats.v_cn_macro_series', 'stats.pboc_depository_corp_survey', 'computed_from', 'for_money_and_credit_series'),
    ('stats.v_cn_macro_series', 'stats.pboc_official_reserve',       'computed_from', 'for_reserve_series'),
    ('stats.v_cn_macro_series', 'stats.pboc_overseas_rmb_assets',    'computed_from', 'for_overseas_holdings_series'),
    -- the macro identity view unions the backing tables (per date, per code)
    ('stats.v_macro_series_identity', 'stats.macro_identity',    'computed_from', 'for_identity'),
    ('stats.v_macro_series_identity', 'stats.us_index',          'computed_from', 'for_us_index_close'),
    ('stats.v_macro_series_identity', 'stats.us_treasury',       'computed_from', 'for_ust_series'),
    ('stats.v_macro_series_identity', 'stats.us_short_rate',     'computed_from', 'for_sofr_iorb_series'),
    ('stats.v_macro_series_identity', 'stats.v_cn_macro_series', 'computed_from', 'for_cn_series')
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
