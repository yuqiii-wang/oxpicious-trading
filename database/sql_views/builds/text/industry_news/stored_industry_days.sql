-- The (industry_id, qa_day) pairs ANY llm_qa category already covers —
-- the industry build's pair-level dedupe: an event day the ai_daily
-- movers (market_daily) or the removed legacy backfill (industry)
-- already explained is never asked again.
-- serves: builds.text.industry_news.
-- args: none
SELECT industry_id, (qa_date AT TIME ZONE 'Asia/Shanghai')::date AS qa_day
FROM llm.llm_qa
WHERE industry_id IS NOT NULL
