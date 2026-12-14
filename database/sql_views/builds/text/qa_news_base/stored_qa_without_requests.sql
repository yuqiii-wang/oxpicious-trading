-- A news build's stored Q&A rows whose request_ids backlink is still
-- empty (the store-time collect_request_ids race) — the backfill pairs
-- them with the producing service's logged chat-completions requests.
-- serves: builds.text.qa_news_base (the shared QaNewsBuild engine).
-- args:
--   category: value text — the llm_qa category the build owns
SELECT qa_id, question
FROM llm.llm_qa
WHERE category = {{category}}::text
  AND request_ids = '{}'
  AND is_active
