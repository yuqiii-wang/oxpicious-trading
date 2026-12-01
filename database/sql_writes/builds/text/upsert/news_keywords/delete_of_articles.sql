-- SQL write action — text.news_keywords DELETE (replace the keyword rows of
-- the given articles).
-- Executed by builds/text/upsert.py (TextUpsert.refresh_keyword_rows)
--
-- Params (asyncpg $n, in order):
--   $1 news_ids  BIGINT[] — the articles whose keyword rows are rewritten
--                         (ix_news_keywords_news_id range per article)
DELETE FROM text.news_keywords WHERE news_id = ANY($1::bigint[])
