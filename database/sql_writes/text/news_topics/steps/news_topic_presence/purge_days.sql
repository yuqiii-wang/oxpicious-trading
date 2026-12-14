-- SQL write action — text.news_topic_presence purge (the recomputed trading days).
-- Executed by text/news_topics/steps.py (TopicPresenceStep.write) before
-- the recomputed rows of the target days are inserted — the per-day
-- equivalent of news_audit's purge_window (a recompute must not leave
-- rows of topics / keywords that dropped out of a day's recount).
--
-- Params (asyncpg $n, in order):
--   $1 days  DATE[] — the trading days being recomputed
DELETE FROM text.news_topic_presence
WHERE date = ANY($1::date[])
