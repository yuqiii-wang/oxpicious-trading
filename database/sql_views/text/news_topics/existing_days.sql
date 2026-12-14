-- The panel's own coverage read (the write connection — an own-target
-- read): every trading day the day ledger holds a row for, with its
-- article count. A zero-article row is an UNCOVERED day (no digested,
-- non-blocked article reached the basis): the incremental planner keeps
-- it a target until its articles arrive, so a repaired upstream gap
-- fills itself in.
SELECT EXTRACT(EPOCH FROM date)::float8 AS date_epoch,
       n_articles
FROM text.news_topic_days
ORDER BY date_epoch
