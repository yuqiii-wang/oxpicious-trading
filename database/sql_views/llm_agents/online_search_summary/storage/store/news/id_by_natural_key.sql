-- Re-find ONE just-upserted text.news row's news_id by its natural key — a
-- PK-index probe on (title_hash, source, date); title_hash is the
-- writer-computed md5(title) (pk_news's title member since 2026-11-20 — the
-- raw title has no index, so a title-keyed match read the whole table).
-- args:
--   title_hash: value text — md5(title), the PK's title member
--   source: value text — the row's source
--   date: value date — the row's date
SELECT news_id
FROM text.news
WHERE title_hash = {{title_hash}}::text
  AND source = {{source}}::text
  AND date = {{date}}::date
