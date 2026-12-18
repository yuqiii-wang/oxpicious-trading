-- SQL write action — text.keyword_taxonomy_state UPSERT (stamp the sources
-- a builds.text run derived — or carried — under the current taxonomy).
-- Executed by builds/text/upsert.py (TextUpsert.store_keyword_fingerprints,
-- executemany: one row per source).
--
-- Params (asyncpg $n, in order, per row):
--   $1 source       TEXT — text.news.source of the loader rows this run covered
--   $2 fingerprint  TEXT — KeywordTaxonomy.fingerprint() of the derivation
INSERT INTO text.keyword_taxonomy_state (source, fingerprint)
VALUES ($1, $2)
ON CONFLICT (source) DO UPDATE
SET fingerprint = EXCLUDED.fingerprint,
    stored_at = now()
