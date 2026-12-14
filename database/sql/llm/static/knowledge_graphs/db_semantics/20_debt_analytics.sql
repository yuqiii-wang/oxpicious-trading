-- ============================================================================
--  Knowledge-graph seed — namespace 0 (DB semantics): the debt analytics
--  chain (analysis.debt_* — the equity-bond premium, the stock-bond
--  see-saw, the treasury-curve PCA factors, the tenor carry & roll-down,
--  the NCD-vs-policy-rate funding gauge and the CN-US spread), each
--  table's source tables. Conventions:
--  .agents/skills/kg-db-semantics. DDL: kg_entities.sql + kg_edges.sql.
--
--  Idempotent — entities upsert on uq_kg_entities_ns_type_name; edges
--  insert only when the (relation, sub_relation, entity_ids) triple is
--  absent.
-- ============================================================================
--  The 'table' entities live in the tables' own database/sql/ DDL files
--  (ONE TABLE = ONE FILE, payload in the leading banner — the corpus
--  rule db_semantics_tables owns them). This seed keeps only the edge
--  INSERTs; edges resolve the entities BY NAME.



INSERT INTO llm.kg_edges (namespace, relation, sub_relation, entity_ids)
SELECT 0, e.relation, e.sub_relation, ARRAY[a.entity_id, b.entity_id]::BIGINT[]
FROM (VALUES
    -- analysis.debt_equity_premium: index earnings yield over the 10Y
    -- treasury yield (analysis.debt_analytics).
    ('analysis.debt_equity_premium',    'analysis.pe',              'computed_from', 'for_pe'),
    ('analysis.debt_equity_premium',    'stats.debt_treasury',      'computed_from', 'for_cb_10y'),
    -- analysis.debt_stock_bond_seesaw: the index's daily return against
    -- the CGB yield change (analysis.debt_analytics).
    ('analysis.debt_stock_bond_seesaw', 'stats.index_basic_stats',  'computed_from', 'for_close'),
    ('analysis.debt_stock_bond_seesaw', 'stats.debt_treasury',      'computed_from', 'for_cgb_yield'),
    -- analysis.debt_curve_pca: the three principal components of the
    -- treasury curve's daily changes.
    ('analysis.debt_curve_pca',         'stats.debt_treasury',      'computed_from', 'for_yield_curve'),
    -- analysis.debt_carry: tenor yield over the DR007 fixing, plus the
    -- curve's one-year roll-down.
    ('analysis.debt_carry',             'stats.debt_treasury',      'computed_from', 'for_yield_curve'),
    ('analysis.debt_carry',             'stats.debt_repo_fixing',   'computed_from', 'for_dr007_fixing'),
    -- analysis.debt_ncd_policy_spread: the 1Y NCD curves against the
    -- two PBoC policy rates.
    ('analysis.debt_ncd_policy_spread', 'stats.debt_credit_curve',  'computed_from', 'for_ncd_1y'),
    ('analysis.debt_ncd_policy_spread', 'stats.debt_mlf',           'computed_from', 'for_mlf_rate'),
    ('analysis.debt_ncd_policy_spread', 'stats.debt_omo',           'computed_from', 'for_omo_7d_rate'),
    -- analysis.debt_policy_bound: every series' spread to the policy
    -- LABEL rate (the 7D OMO step, then the overnight 1.25% from
    -- 2026-11-02) with its trailing band + rank and the episode-first
    -- hysteresis machine (credit / NCD / money-market legs only; the
    -- treasury legs carry the context) — the Short-Term Movs panel's
    -- Policy Bound type (2026-12-06; the machine refactored 2026-12-13).
    ('analysis.debt_policy_bound',      'stats.debt_credit_curve',  'computed_from', 'for_yield'),
    ('analysis.debt_policy_bound',      'stats.debt_treasury',      'computed_from', 'for_yield'),
    ('analysis.debt_policy_bound',      'stats.debt_omo',           'computed_from', 'for_policy_rate_step'),
    -- analysis.debt_seesaw_signal: the DEBT side of the stock-bond
    -- see-saw (the yield-high turn ladder + the equity driver's gated
    -- blow-off rotation) — the Short-Term Movs panel's See-Saw type
    -- (2026-12-07; the rule classes refactored 2026-12-13).
    ('analysis.debt_seesaw_signal',     'stats.debt_credit_curve',  'computed_from', 'for_yield'),
    ('analysis.debt_seesaw_signal',     'stats.debt_treasury',      'computed_from', 'for_yield'),
    ('analysis.debt_seesaw_signal',     'stats.index_basic_stats',  'computed_from', 'for_driver_close'),
    -- analysis.debt_cn_us_spread: the matched CGB / UST yields (中美利差)
    ('analysis.debt_cn_us_spread',      'stats.debt_treasury',      'computed_from', 'for_cgb_yield'),
    ('analysis.debt_cn_us_spread',      'stats.us_treasury',        'computed_from', 'for_ust_yield'),
    -- analysis.debt_yield_streaks: band-break episodes of the ChinaBond
    -- yield series above/below their own trailing percentile band
    -- (yields historically high or low). analysis.debt_roof_floor_lines
    -- reads the same sources (the roof/floor anchor lines + the
    -- short-term signal rule since 2026-12-01) — its edges sit in the
    -- DDL-banner-driven rule corpus, not here.
    ('analysis.debt_yield_streaks',     'stats.debt_treasury',      'computed_from', 'for_cgb_yield'),
    ('analysis.debt_yield_streaks',     'stats.debt_credit_curve',  'computed_from', 'for_credit_yield')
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
