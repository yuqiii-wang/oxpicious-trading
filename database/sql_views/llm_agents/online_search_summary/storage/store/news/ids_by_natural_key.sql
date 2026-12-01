-- Stored news_id per natural key for a batch of stored/just-upserted rows —
-- PK-index probes on (title_hash, source, date). title_hash is the
-- writer-computed md5(title) (pk_news's title member since 2026-11-20 — the
-- raw title has no index, so a title-keyed match read the whole table).
-- args:
--   title_hashes: value text[] — md5(title) per row, parallel to the other arrays
--   sources: value text[] — row sources
--   dates: value date[] — row dates
SELECT n.news_id, n.title, n.source, n.date
FROM unnest({{title_hashes}}::text[], {{sources}}::text[], {{dates}}::date[])
       AS k(title_hash, source, date)
JOIN text.news n USING (title_hash, source, date)
