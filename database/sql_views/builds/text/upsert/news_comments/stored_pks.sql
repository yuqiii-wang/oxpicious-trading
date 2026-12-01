-- Stored comment primary keys among a parsed batch — the pre-load PK check
-- (a re-loaded artifact must not re-write comments it already stored).
-- PK-index probes on (source, comment_id); in-batch duplicates return
-- twice, harmless for the set the caller builds.
-- args:
--   sources: value text[] — parsed comment sources
--   comment_ids: value bigint[] — parsed platform comment ids, parallel to sources
SELECT c.source, c.comment_id
FROM unnest({{sources}}::text[], {{comment_ids}}::bigint[]) AS k(source, comment_id)
JOIN text.news_comments c USING (source, comment_id)
