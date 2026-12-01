-- Stored text.news state, read BEFORE the news upsert — the build's change
-- detection: the parsed rows are compared against these columns to decide
-- which articles this run upserts / re-keywords / re-indexes
-- (builds.text.upsert.plan_article_writes), and the zhihu loader claims
-- stored titles from it (the duplicate-row guard).
-- needs_tsv: the row still has no search vector (indexed this run).
-- No args.
SELECT news_id, title, source, date, word_count, industry_id, sector_id,
       author, url, votes, (search_tsv IS NULL) AS needs_tsv
FROM text.news
