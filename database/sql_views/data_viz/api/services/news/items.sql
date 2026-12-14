-- News items — one page of articles for the feed cards (comment_count
-- rides a subquery over text.news_comments; snippet is the content's head;
-- sentiment_level / category / is_fake_news / is_funding / importance_rank
-- are the article's text.news_digestions row — NULL while the article is
-- not yet digested; category and importance_rank decode through label_dim
-- via the caller's decode fragments). Serves GET /api/news/items.
-- args:
--   where_clause: fragment — "WHERE <scope/search/date conditions>" / ""
--     (caller-built; may carry params)
--   limit: fragment — clamped page size int (caller-built literal)
--   offset: fragment — clamped page offset int (caller-built literal)
--   category_decode: fragment — label_dim decode of d.category
--     (labelDecodeSql('news_category', 'd.category'))
--   importance_decode: fragment — label_dim decode of d.importance_rank
--     (labelDecodeSql('news_importance', 'd.importance_rank'))
SELECT n.news_id, n.title, n.source, n.date::text AS date, n.url,
       n.author, n.industry_id, n.sector_id, n.votes, n.is_big_fluctuation,
       (SELECT COUNT(*)::int FROM text.news_comments c
         WHERE c.news_id = n.news_id) AS comment_count,
       d.sentiment_level,
       {{category_decode}} AS category,
       d.is_fake_news,
       d.is_funding,
       d.importance_rank,
       {{importance_decode}} AS importance_label,
       -- LEFT(NULL, n) is NULL: no guard needed for the missing content;
       -- the ````ocr fenced blocks (image → text enrichment) are stripped
       -- first so the 2-line snippet never shows fence lines/URLs
       LEFT(btrim(regexp_replace(n.content, '````ocr[^\n]*\n(?:[\s\S]*?)\n````', '', 'g')), 200) AS snippet
  FROM text.news n
  LEFT JOIN text.news_digestions d ON d.news_id = n.news_id
  -- Exact (provider, author) prestige override first, then provider-level
  -- fallback (author = '') — mirrors authors.sql so central wire authors
  -- (gov | 新华社) outrank non-market ministries (gov | 教育部网站).
  LEFT JOIN static.news_prestige pa ON pa.provider = n.source AND pa.author = n.author
  LEFT JOIN static.news_prestige pp ON pp.provider = n.source AND pp.author = ''
  {{where_clause}}
 -- Within each day: policy importance tier first (2 central > 1 ministry >
 -- 0 general / NULL unranked tied at 0 so routine rank-0 posts never jump
 -- ahead of unranked higher-prestige articles), then curated provider/author
 -- prestige rank, then votes.
 ORDER BY n.date DESC,
          COALESCE(d.importance_rank, 0) DESC,
          COALESCE((pa.prestige->>'rank')::int, (pp.prestige->>'rank')::int) NULLS LAST,
          n.votes DESC NULLS LAST, n.source ASC, n.news_id ASC
 LIMIT {{limit}} OFFSET {{offset}}
