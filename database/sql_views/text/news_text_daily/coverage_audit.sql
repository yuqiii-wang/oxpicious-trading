-- The pipeline's ARTICLE-DAY PROBE — text.news_coverage_audit rows
-- (built by text.news_audit's CoverageAuditStep): per (trading day,
-- industry) article counts with '000001' as the whole-market rollup row.
-- It only tells the incremental run WHICH trading days carry articles
-- (the target set: article days missing from the panel + the grace
-- tail — the probe loads from the OLDEST existing row so a pipeline-down
-- gap longer than the grace window still heals); the mood metrics
-- themselves never read it. FAKES ARE SUBTRACTED HERE (n_articles -
-- n_fake — the fake-news detector verdicts on text.news_digestions); the
-- audit table itself keeps the raw counts (n_fake is its own audit
-- metric). Dates ride as epoch float8 (the cudf DB-read convention); the
-- counts are already calendar-rolled by the audit (weekend articles sit
-- on the next trading day).
-- args:
--   from_date: value date — earliest audit date to load (a warmup bound)
SELECT EXTRACT(EPOCH FROM c.date)::float8 AS date_epoch,
       c.industry_id,
       (c.n_articles - c.n_fake)::int4 AS n_articles
FROM text.news_coverage_audit c
WHERE c.date >= {{from_date}}::date
