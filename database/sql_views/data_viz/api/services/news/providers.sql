-- News providers for the provider filter chips — every DISTINCT
-- text.news.source with its article count, ordered by the curated
-- static.news_prestige rank first (provider-level rows, author=''),
-- then by count — the LLM-query reference downloads (search-engine
-- media names) rank after the curated pipeline/portal providers.
-- prestige rides along for the UI chip tooltip; the registry's
-- provider_type / news_type codes + their label_dim decodes ride along
-- for the provider menu's first level (group by provider family) and
-- its news-type mode. Scoped by everything EXCEPT the source itself
-- (selecting a provider narrows the other chips, not this list).
-- Serves GET /api/news/providers.
-- args:
--   where_clause: fragment — "WHERE <scope/search/author conditions>" /
--     "" (caller-built; may carry params)
--   provider_type_decode: fragment — label_dim decode of
--     np.provider_type (labelDecodeSql('provider_type', 'np.provider_type'))
--   news_type_decode: fragment — label_dim decode of np.news_type
--     (labelDecodeSql('news_type', 'np.news_type'))
SELECT n.source AS provider, COUNT(*)::text AS n, p.prestige,
       COALESCE(np.provider_type, 3) AS provider_type,
       {{provider_type_decode}} AS provider_type_label,
       COALESCE(np.news_type, 0) AS news_type,
       {{news_type_decode}} AS news_type_label
  FROM text.news n
  LEFT JOIN static.news_prestige p ON p.provider = n.source AND p.author = ''
  LEFT JOIN text.news_providers np ON np.source = n.source AND np.author = ''
 {{where_clause}}
 GROUP BY n.source, p.prestige, np.provider_type, np.news_type
 ORDER BY (p.prestige->>'rank')::int NULLS LAST, COUNT(*) DESC, n.source ASC
