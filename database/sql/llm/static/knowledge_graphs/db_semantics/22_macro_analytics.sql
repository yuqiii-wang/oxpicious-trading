-- ============================================================================
--  Knowledge-graph seed — namespace 0 (DB semantics): the macro analytics
--  chain (analysis.macro_* — the overnight pass-through, the half-year
--  transmission regime, the market daily rates / commodities
--  pass-through and the 7D OMO policy events), each table's source
--  tables. Conventions: .agents/skills/kg-db-semantics. DDL:
--  kg_entities.sql + kg_edges.sql.
--
--  Idempotent — entities upsert on uq_kg_entities_ns_type_name; edges
--  insert only when the (relation, sub_relation, entity_ids) triple is
--  absent.
-- ============================================================================
--  The 'table' entities live in the tables' own database/sql/ DDL files
--  (ONE TABLE = ONE FILE, payload in the leading banner — the corpus
--  rule db_semantics_tables owns them). This seed keeps only the edge
--  INSERTs; edges resolve the entities BY NAME.
--
--  Every edge is grounded in the pipeline's fetch templates
--  (database/sql_views/analysis/macro_analytics/fetch/) and the step
--  docstrings (analysis/macro_analytics/steps/): the overnight window of
--  a CN date is the US / global sessions labelled in [prev bar date,
--  date) — the timing rule every table below rests on.



INSERT INTO llm.kg_edges (namespace, relation, sub_relation, entity_ids)
SELECT 0, e.relation, e.sub_relation, ARRAY[a.entity_id, b.entity_id]::BIGINT[]
FROM (VALUES
    -- analysis.macro_overnight_passthrough: each index's open gap / day /
    -- open→close return against the US / global overnight window
    -- (analysis.macro_analytics).
    ('analysis.macro_overnight_passthrough', 'stats.index_basic_stats',  'computed_from', 'for_ohlcv'),
    ('analysis.macro_overnight_passthrough', 'stats.us_index',          'computed_from', 'for_us_index_close'),
    ('analysis.macro_overnight_passthrough', 'stats.us_treasury',       'computed_from', 'for_ust_yield'),
    ('analysis.macro_overnight_passthrough', 'stats.macro_basic_stats', 'computed_from', 'for_global_market_close'),
    -- analysis.macro_market_regime: the cross-index half-year medians of
    -- the per-index pass-through + the US / global co-movements.
    ('analysis.macro_market_regime',         'analysis.macro_overnight_passthrough', 'computed_from', 'for_passthrough_corr'),
    ('analysis.macro_market_regime',         'analysis.macro_market_daily',          'computed_from', 'for_market_daily_corr'),
    ('analysis.macro_market_regime',         'stats.us_index',          'computed_from', 'for_us_index_close'),
    ('analysis.macro_market_regime',         'stats.us_treasury',       'computed_from', 'for_ust_yield'),
    ('analysis.macro_market_regime',         'stats.macro_basic_stats', 'computed_from', 'for_global_market_close'),
    -- analysis.macro_market_daily: the overnight moves into each ChinaBond
    -- curve date + the CGB changes, the SGE returns and the liquidity
    -- gauges.
    ('analysis.macro_market_daily',          'stats.debt_treasury',      'computed_from', 'for_cgb_yield'),
    ('analysis.macro_market_daily',          'stats.us_index',           'computed_from', 'for_us_index_close'),
    ('analysis.macro_market_daily',          'stats.us_treasury',        'computed_from', 'for_ust_yield'),
    ('analysis.macro_market_daily',          'stats.macro_basic_stats',  'computed_from', 'for_global_market_close'),
    ('analysis.macro_market_daily',          'stats.debt_omo',           'computed_from', 'for_omo_7d_rate'),
    ('analysis.macro_market_daily',          'stats.debt_repo_fixing',   'computed_from', 'for_dr007_fixing'),
    ('analysis.macro_market_daily',          'stats.debt_repo',          'computed_from', 'for_repo_outstanding'),
    -- analysis.macro_policy_events: each 7D OMO rate step with the CGB /
    -- equity answers from the pre-event close.
    ('analysis.macro_policy_events',         'stats.debt_omo',           'computed_from', 'for_omo_7d_rate'),
    ('analysis.macro_policy_events',         'stats.debt_treasury',      'computed_from', 'for_cb_10y'),
    ('analysis.macro_policy_events',         'stats.index_basic_stats',  'computed_from', 'for_close')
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
