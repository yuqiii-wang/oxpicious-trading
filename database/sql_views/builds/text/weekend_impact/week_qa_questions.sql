-- The llm_qa questions of ONE weekend grain's window (the QA half of
-- "news and qa") — the weekend aggregate ask's context lines. Failed
-- explanations (refusal boilerplate) and the calling build's own
-- category are excluded: a rerun's asks must stay self-contained and
-- never cite the rows they are about to build.
-- serves: builds.text.weekend_impact.
-- args:
--   window_start: value date — the window's first day (inclusive)
--   window_end: value date — the window's last day (inclusive)
--   exclude_category: value text — the calling build's own llm_qa category
SELECT (qa_date AT TIME ZONE 'Asia/Shanghai')::date AS qa_day,
       category,
       question
FROM llm.llm_qa
WHERE is_active
  AND NOT is_failed_explanation
  AND category IS DISTINCT FROM {{exclude_category}}::text
  AND (qa_date AT TIME ZONE 'Asia/Shanghai')::date
        BETWEEN {{window_start}}::date AND {{window_end}}::date
ORDER BY qa_date
