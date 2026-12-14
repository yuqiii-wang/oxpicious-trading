-- The questions a news build's category already stored (active rows) —
-- the stored dates of the missing-date build: a planned ask whose exact
-- question text is already in llm.llm_qa is stored, never re-requested.
-- serves: builds.text.qa_news_base (debt_news, industry_news and
-- macro_news — the shared QaNewsBuild engine).
-- args:
--   category: value text — the llm_qa category the build owns
SELECT question
FROM llm.llm_qa
WHERE category = {{category}}::text
  AND is_active
