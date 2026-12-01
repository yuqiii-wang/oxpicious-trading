-- Source-data audit — the AI daily search-reference hits: every text.news
-- row whose source sits OUTSIDE the news pipeline registry (the media
-- names + 'web' the AI daily loader stores its reference hits under).
-- One row. text.news.source is a PK member, so it is never NULL.
-- Executed by builds/text/src_data_audit.py (TextSourceDataAudit).
-- args:
--   pipeline_sources: value text[] — builds.text.loaders.ALL_SOURCES
SELECT COUNT(*)             AS n_rows,
       COUNT(DISTINCT date) AS n_days,
       MIN(date)            AS first_date,
       MAX(date)            AS last_date
  FROM text.news
 WHERE source <> ALL({{pipeline_sources}}::text[])
