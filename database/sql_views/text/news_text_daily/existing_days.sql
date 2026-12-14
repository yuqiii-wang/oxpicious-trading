-- The trading days the panel ALREADY speaks for in the produced scope
-- kinds — the incremental target set's complement (missing article days
-- = article days minus these). Scoped on purpose: the table also keeps
-- LEGACY rows of the no-longer-produced scope kinds, and a day that
-- only they cover must still count as missing.
-- args:
--   scope_kinds: value int[] — the produced scope kinds' label codes
SELECT DISTINCT EXTRACT(EPOCH FROM m.date)::float8 AS date_epoch
FROM text.news_text_daily m
WHERE m.scope_kind = ANY({{scope_kinds}}::int4[])
