-- text.news_digestions rows still WITHOUT at least one jev verdict read —
-- the resumable queue of the verdict backfill (a NULL p_* = that verdict
-- not yet read: rows digested before the column shipped, and the chat
-- engine's rows, which never carry one). Rows the pipeline digests since
-- a column shipped carry that read, so an interrupted backfill resumes at
-- exactly the remainder.
-- Each verdict rides a `need_<key>` flag (TRUE = still to read for that
-- row), so one pass reads exactly the missing verdicts of every row.
-- The FUNDING and IMPORTANCE reads are KEYWORD-GATED (2026-12-07,
-- user-directed init filter): a row queues for them only when its
-- article matches a static.keyword_maps row of the family
-- (kw_category_type 'funding' / 'official', resolved through label_dim —
-- never a hardcoded code) by raw substring over title/content. A
-- below-gate row keeps its NULL p_funding / importance_score forever —
-- widening the vocabulary admits it on the next backfill.
-- PERFORMANCE SHAPE (2026-12-08, monitor.sql_audit 279s -> ~20s): each
-- gate's keyword list resolves ONCE into a MATERIALIZED CTE (the
-- former per-row EXISTS joined label_dim x keyword_maps INSIDE the
-- strpos filter, so every digestion row strpos-scanned all ~1,418
-- keyword rows, detoasting the 15KB content each time), the row set `q`
-- is MATERIALIZED so the outer OR reads stored flags instead of
-- re-running the gates, and the raw-NULL pre-filter prunes fully-read
-- rows before any strpos runs. The TOASTed article `content` is joined
-- back ONLY for the final (limited) queue rows — `q` carries the short
-- columns and flags, never content.
-- The verdict list is spelled out here (it is SQL): adding a verdict
-- (llm_agents.news_digestions.jev_digest.VERDICT_READS) means adding its
-- p_* to the WHERE, a need_<key> select item, its count column in
-- unread_verdicts_count and its own write action; the importance score
-- read adds its match/need pair the same way (its write action is
-- set_importance_rank — the rounded rank + raw score).
-- Serves python -m llm_agents.news_digestions backfill-verdicts.
-- args:
--   start_date: value date — only rows dated on/after (NULL = no bound)
--   end_date: value date — only rows dated on/before (NULL = no bound)
--   limit: value bigint — max rows (NULL = no limit)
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
q AS MATERIALIZED (
    SELECT n.news_id, n.title, n.date, n.source,
           n.author, n.industry_id, n.word_count,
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
     WHERE (d.p_stimulus IS NULL OR d.p_market IS NULL OR d.p_industry IS NULL
            OR d.p_funding IS NULL OR d.importance_score IS NULL)
       AND ({{start_date}}::date IS NULL OR n.date >= {{start_date}}::date)
       AND ({{end_date}}::date IS NULL OR n.date <= {{end_date}}::date)
)
SELECT q.news_id, n.content, q.title, q.date, q.source, q.author,
       q.industry_id, q.word_count,
       q.need_stimulus, q.need_market, q.need_industry, q.need_funding,
       q.need_importance
  FROM q
  JOIN text.news n ON n.news_id = q.news_id
 WHERE q.need_stimulus OR q.need_market OR q.need_industry
    OR q.need_funding OR q.need_importance
 ORDER BY q.date DESC, q.news_id DESC
 LIMIT {{limit}}
