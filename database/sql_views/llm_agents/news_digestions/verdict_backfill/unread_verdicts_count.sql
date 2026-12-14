-- How many text.news_digestions rows still lack each jev verdict read —
-- the verdict backfill's closing counts (the queue view's unbounded
-- twin: one column per registered verdict, never limited). The funding /
-- importance columns carry their keyword gate (the queue view's EXISTS
-- against static.keyword_maps, resolved through label_dim), so they
-- count only the rows a read can ever reach; the verdict list is spelled
-- out here — see unread_verdicts.
-- PERFORMANCE SHAPE (2026-12-08, monitor.sql_audit 164s -> ~12s): each
-- gate's keyword list resolves ONCE into a MATERIALIZED CTE and the
-- gated article set `m` is built once — the two FILTER aggregates read
-- its stored flags instead of re-running the per-row EXISTS subplans
-- (the former shape strpos-scanned all ~1,418 keyword rows per
-- digestion row, twice).
-- Serves python -m llm_agents.news_digestions backfill-verdicts.
-- No args.
WITH funding_kw AS MATERIALIZED (
    SELECT km.keyword
      FROM static.label_dim l
      JOIN static.keyword_maps km ON km.category_type = l.code
     WHERE l.domain = 'kw_category_type' AND l.label = 'funding'
),
official_kw AS MATERIALIZED (
    SELECT km.keyword
      FROM static.label_dim l
      JOIN static.keyword_maps km ON km.category_type = l.code
     WHERE l.domain = 'kw_category_type' AND l.label = 'official'
),
m AS MATERIALIZED (
    SELECT n.news_id,
           d.p_stimulus IS NULL AS need_stimulus,
           d.p_market IS NULL AS need_market,
           d.p_industry IS NULL AS need_industry,
           d.p_funding IS NULL AND EXISTS (
             SELECT 1 FROM funding_kw kw
             WHERE strpos(n.title, kw.keyword) > 0 OR
                   strpos(COALESCE(n.content, ''), kw.keyword) > 0
           ) AS need_funding,
           d.importance_score IS NULL AND EXISTS (
             SELECT 1 FROM official_kw kw
             WHERE strpos(n.title, kw.keyword) > 0 OR
                   strpos(COALESCE(n.content, ''), kw.keyword) > 0
           ) AS need_importance
      FROM text.news_digestions d
      JOIN text.news n ON n.news_id = d.news_id
)
SELECT COUNT(*) FILTER (WHERE need_stimulus) AS stimulus,
       COUNT(*) FILTER (WHERE need_market) AS market,
       COUNT(*) FILTER (WHERE need_industry) AS industry,
       COUNT(*) FILTER (WHERE need_funding) AS funding,
       COUNT(*) FILTER (WHERE need_importance) AS importance
  FROM m
