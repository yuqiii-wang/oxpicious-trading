-- Whether llm.llm_qa changed since its keyword audit was last rewritten.
-- The audit (llm.llm_qa_keywords) is a whole-table rewrite over the ACTIVE
-- Q&A rows; every writer of llm_qa stamps updated_at (insert default,
-- update_row, deactivate) and a rewrite stamps the keyword rows' created_at,
-- so "newest active Q&A write newer than the newest keyword row" is the
-- changed signal. NULL (no keyword rows yet) reads as changed.
-- No args.
SELECT (SELECT max(updated_at) FROM llm.llm_qa WHERE is_active)
       > (SELECT max(created_at) FROM llm.llm_qa_keywords) AS changed
