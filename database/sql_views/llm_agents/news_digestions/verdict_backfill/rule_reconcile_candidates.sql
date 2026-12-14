-- Already-digested rows that may need a deterministic policy-importance or
-- central-meeting stimulus rule reconciliation (zero jev forwards — re-derives
-- importance_rank / is_stimulus from stored importance_score / p_stimulus via
-- llm_agents.news_digestions.jev_digest.IMPORTANCE_RESOLVER).
-- Plain index-friendly predicates only (no CASE WHEN); Python applies the exact
-- title regexes and updates only rows whose derived column actually flips.
-- Serves llm_agents.news_digestions.verdict_backfill.VerdictBackfill._reconcile_rules.
-- args:
--   start_date: value date — only rows dated on/after (NULL = no bound)
--   end_date: value date — only rows dated on/before (NULL = no bound)
--   pboc_sources: value text[] — PBoC sources floored at ministry rank (>= 1)
--   official_sources: value text[] — official PRC sources checked for central-meeting title floor
--   central_floor_score: value double precision — minimum stored importance_score for title floor
--   central_stimulus_min_p: value double precision — minimum stored p_stimulus for rank-2 economic meeting stimulus preservation
SELECT n.news_id, n.source, n.title,
       d.importance_score, d.importance_rank,
       d.p_stimulus, d.is_stimulus, d.is_market
  FROM text.news_digestions d
  JOIN text.news n ON n.news_id = d.news_id
 WHERE ({{start_date}}::date IS NULL OR n.date >= {{start_date}}::date)
   AND ({{end_date}}::date IS NULL OR n.date <= {{end_date}}::date)
   AND (
         (n.source = ANY({{pboc_sources}}::text[])
          AND d.importance_score IS NOT NULL
          AND COALESCE(d.importance_rank, 0) < 1)
      OR (n.source = ANY({{official_sources}}::text[])
          AND d.importance_score >= {{central_floor_score}}::double precision
          AND COALESCE(d.importance_rank, 0) < 2)
      OR (d.importance_rank = 2
          AND d.is_market
          AND NOT d.is_stimulus
          AND d.p_stimulus >= {{central_stimulus_min_p}}::double precision)
       )
 ORDER BY n.date DESC, n.news_id DESC
