-- SQL write action — llm.llm_qa DELETE (purge one news build category's
-- Q&A rows).
-- Executed by builds/text/qa_news_base.py QaNewsBuild._purge
-- (--force: purge the category's rows, then rebuild every planned ask)
-- — the debt_news, industry_news and macro_news builds.
--
-- llm.llm_qa_refs rows CASCADE away with each qa row (fk_llm_qa_refs_qa);
-- the rows' news-group provenance (text.news_groups) is cleaned by
-- purge_orphan_groups.sql right after this.
--
-- Params (asyncpg $n, in order):
--   $1 category  TEXT — the llm_qa category to purge
DELETE FROM llm.llm_qa
WHERE category = $1::text
