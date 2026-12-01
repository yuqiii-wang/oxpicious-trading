-- Source-data audit — per-source coverage over text.news: for each of the
-- given sources, how many articles / distinct article dates it holds and
-- its first / last date (one row per source that has rows; a source with
-- no rows returns nothing and the caller audits it as empty).
-- Executed by builds/text/src_data_audit.py (TextSourceDataAudit): the
-- news pipeline sources and the AI daily answers member (source ai_daily).
-- args:
--   sources: value text[] — the text.news sources to aggregate
SELECT source,
       COUNT(*)             AS n_rows,
       COUNT(DISTINCT date) AS n_days,
       MIN(date)            AS first_date,
       MAX(date)            AS last_date
  FROM text.news
 WHERE source = ANY({{sources}}::text[])
 GROUP BY source
 ORDER BY source
