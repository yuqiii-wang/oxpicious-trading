-- SQL write action — llm.llm_qa UPDATE (backfill the request_ids
-- backlink of one stored row; guarded to empty-only so a linked row is
-- never rewritten).
-- Executed by builds/text/qa_news_base.py
-- QaNewsBuild._backfill_request_ids (the post-run request-log
-- backfill of the debt/industry/macro news builds).
--
-- Params (asyncpg $n, in order):
--   $1 qa_id        BIGINT — the row to link
--   $2 request_ids  BIGINT[] — this flow's chat-completions request ids
UPDATE llm.llm_qa
SET request_ids = $2::bigint[],
    updated_at  = now()
WHERE qa_id = $1::bigint
  AND request_ids = '{}'
