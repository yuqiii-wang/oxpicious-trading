-- Stored news_id per natural key (title_hash, source, date) for a batch of
-- parsed rows — PK-index probes (pk_news). The build reads the ids of the
-- articles it just wrote / is about to re-keyword instead of re-reading the
-- whole table; the hash of the row title is passed (md5(title) — the PK's
-- title member since 2026-11-20; the raw title has no index).
-- args:
--   title_hashes: value text[] — md5(title) per row, parallel to the other arrays
--   sources: value text[] — row sources
--   dates: value date[] — row dates
SELECT n.news_id, n.title, n.source, n.date
FROM unnest({{title_hashes}}::text[], {{sources}}::text[], {{dates}}::date[])
       AS k(title_hash, source, date)
JOIN text.news n USING (title_hash, source, date)
