-- ============================================================================
--  Knowledge-graph seed — namespace 0 (DB semantics): the debt / money-rate
--  chain (stats.debt_calendar — the session calendar — + the PBoC and
--  market rate tables + the ChinaBond yield-curve identity) and the PBoC
--  open-market announcements. Conventions:
--  .agents/skills/kg-db-semantics. DDL: kg_entities.sql + kg_edges.sql.
--
--  Idempotent — entities upsert on uq_kg_entities_ns_type_name; edges
--  insert only when the (relation, sub_relation, entity_ids) triple is
--  absent. Also carries stats.v_debt_daily's edges (the view entity is
--  seeded in 03, its member entities here).
-- ============================================================================
--  2026-11-09: the 'table' entities migrated to the corpus rule
--  db_semantics_tables; since 2026-11-10 the payloads live in the
--  tables' own database/sql/ DDL files — ONE TABLE = ONE FILE, payload
--  in the leading banner (formerly the parallel database/kg_tables/
--  corpus, filename = the schema-qualified name). This seed keeps
--  only what doesn't fit a rule: the edge INSERTs and the DB
--  view entities. The rule's ledger owns the migrated tables;
--  edges here still resolve them BY NAME.
--
--  2026-11-29: the date-keyed leaves anchor on stats.debt_calendar (the
--  family's session calendar); stats.debt_identity became the per-curve
--  (code, date) identity of the ChinaBond yield curves — named by
--  static.debt_classification, derived from the two curve tables. The
--  API's yield-curve read path (static.debt_classification ⋈ the curve
--  tables) is a sql_views template, so its reads_from edges come from the
--  sql_view_semantics rule — none are hand-seeded here.



INSERT INTO llm.kg_edges (namespace, relation, sub_relation, entity_ids)
SELECT 0, e.relation, e.sub_relation, ARRAY[a.entity_id, b.entity_id]::BIGINT[]
FROM (VALUES
    -- Debt sub-tables FK debt_calendar (the session calendar) on date
    ('stats.debt_omo',           'stats.debt_calendar', 'anchored_by',   'for_date'),
    ('stats.debt_repo',          'stats.debt_calendar', 'anchored_by',   'for_date'),
    ('stats.debt_outright_repo', 'stats.debt_calendar', 'anchored_by',   'for_date'),
    ('stats.debt_mlf',           'stats.debt_calendar', 'anchored_by',   'for_date'),
    ('stats.debt_shibor',        'stats.debt_calendar', 'anchored_by',   'for_date'),
    ('stats.debt_treasury',      'stats.debt_calendar', 'anchored_by',   'for_date'),
    ('stats.debt_lpr',           'stats.debt_calendar', 'anchored_by',   'for_date'),
    ('stats.debt_repo_fixing',   'stats.debt_calendar', 'anchored_by',   'for_date'),
    ('stats.debt_credit_curve',  'stats.debt_calendar', 'anchored_by',   'for_date'),
    ('stats.debt_cds',           'stats.debt_calendar', 'anchored_by',   'for_date'),
    -- the credit curve's spread column derives from the same-tenor
    -- treasury curve row (builds.bond.credit_curve)
    ('stats.debt_credit_curve',  'stats.debt_treasury', 'computed_from', 'for_spread'),
    -- the treasury and credit yield curves are the debt family's two
    -- curve facts (risk-free vs credit side)
    ('stats.debt_credit_curve',  'stats.debt_treasury', 'similar_to',    'about_yield_curves'),
    -- the yield-curve identity: which curve published which session —
    -- its keys and names come from the debt-type classification and the
    -- two curve tables, its sessions from the calendar (builds.bond)
    ('stats.debt_identity',      'static.debt_classification', 'computed_from', 'for_names'),
    ('stats.debt_identity',      'stats.debt_treasury',     'computed_from', 'for_curve_sessions'),
    ('stats.debt_identity',      'stats.debt_credit_curve', 'computed_from', 'for_curve_sessions'),
    ('stats.debt_identity',      'stats.debt_calendar',     'anchored_by',   'for_date'),
    -- the credit rows carry the classification's curve key
    ('stats.debt_credit_curve',  'static.debt_classification', 'joins_on', 'for_credit_curve_code'),
    -- v_debt_daily (entity seeded in 03) joins the debt chain per date
    ('stats.v_debt_daily', 'stats.debt_calendar', 'computed_from', 'for_identity'),
    ('stats.v_debt_daily', 'stats.debt_treasury', 'computed_from', 'for_treasury_yield'),
    ('stats.v_debt_daily', 'stats.debt_shibor',   'computed_from', 'for_shibor'),
    ('stats.v_debt_daily', 'stats.debt_omo',      'computed_from', 'for_policy_ops')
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
