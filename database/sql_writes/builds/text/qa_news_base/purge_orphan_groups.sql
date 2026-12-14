-- SQL write action — text.news_groups DELETE (drop Q&A news groups no
-- llm.llm_qa row points at any more, i.e. the provenance groups orphaned
-- by purge_category.sql — every llm_qa-created group is 1:1 with its qa
-- row and carries the 'qa: ' name prefix ensure_news_group stamps).
-- Executed by builds/text/qa_news_base.py QaNewsBuild._purge
-- (--force only).
--
-- Params (asyncpg $n, in order): none
-- Two statements (no params — asyncpg's simple query protocol runs
-- both): the junction rows go FIRST or the group DELETE dies on
-- fk_news_group_items_news_groups (no cascade — 2026-12-06, hit by the
-- weekend impact build's first --force).
DELETE FROM text.news_group_items items
USING text.news_groups g
WHERE items.news_group_id = g.news_group_id
  AND g.news_group_name LIKE 'qa: %'
  AND NOT EXISTS (
      SELECT 1 FROM llm.llm_qa q
      WHERE q.news_group_id = g.news_group_id);

DELETE FROM text.news_groups g
WHERE g.news_group_name LIKE 'qa: %'
  AND NOT EXISTS (
      SELECT 1 FROM llm.llm_qa q
      WHERE q.news_group_id = g.news_group_id)
