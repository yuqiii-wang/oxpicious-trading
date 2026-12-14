-- A producing service's logged chat-completions requests (the request
-- log the request_ids backlink points into) with their raw payloads —
-- the caller pairs each stored question to the request whose payload
-- embeds it.
-- serves: builds.text.qa_news_base (the shared QaNewsBuild engine).
-- args:
--   service: value text — the producing flow's service name
SELECT request_id, request_payload
FROM llm.llm_requests
WHERE service = {{service}}::text
  AND endpoint LIKE '%/chat/completions'
  AND NOT is_failed
ORDER BY request_id
