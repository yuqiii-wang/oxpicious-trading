-- Stored keyword-taxonomy fingerprints per news source — which taxonomy
-- each source's in-scope articles were last tagged + extracted under
-- (builds.text.keywords.taxonomy_fingerprint). The build compares them
-- with the current fingerprint: an equal stamp lets an unchanged article
-- carry its stored tags and keyword rows (ArticleTagger); a missing or
-- different one re-derives the source and rewrites its keyword rows.
-- No args.
SELECT source, fingerprint
FROM text.keyword_taxonomy_state
