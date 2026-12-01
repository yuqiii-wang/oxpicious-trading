-- News items — one page of articles for the feed cards (comment_count
-- rides a subquery over text.news_comments; snippet is the content's head;
-- sentiment_level / category / is_fake_news are the article's
-- text.news_digestions row — NULL while the article is not yet digested;
-- category decodes through label_dim 'news_category' via the caller's
-- decode fragment). Serves GET /api/news/items.
-- args:
--   where_clause: fragment — "WHERE <scope/search/date conditions>" / ""
--     (caller-built; may carry params)
--   limit: fragment — clamped page size int (caller-built literal)
--   offset: fragment — clamped page offset int (caller-built literal)
--   category_decode: fragment — label_dim decode of d.category
--     (labelDecodeSql('news_category', 'd.category'))
SELECT n.news_id, n.title, n.source, n.date::text AS date, n.url,
       n.author, n.industry_id, n.sector_id, n.votes, n.is_big_fluctuation,
       (SELECT COUNT(*)::int FROM text.news_comments c
         WHERE c.news_id = n.news_id) AS comment_count,
       d.sentiment_level,
       {{category_decode}} AS category,
       d.is_fake_news,
       -- LEFT(NULL, n) is NULL: no guard needed for the missing content;
       -- the ````ocr fenced blocks (image → text enrichment) are stripped
       -- first so the 2-line snippet never shows fence lines/URLs
       LEFT(btrim(regexp_replace(n.content, '````ocr[^\n]*\n(?:[\s\S]*?)\n````', '', 'g')), 200) AS snippet
  FROM text.news n
  LEFT JOIN text.news_digestions d ON d.news_id = n.news_id
  -- the curated prestige rank orders each day BEFORE votes: vote-less
  -- official items (the gov / pboc pipelines — votes exist on zhihu only)
  -- surface at the top of their day instead of sinking under every voted post
  LEFT JOIN static.news_prestige p ON p.provider = n.source AND p.author = ''
  {{where_clause}}
 ORDER BY n.date DESC, (p.prestige->>'rank')::int NULLS LAST,
          n.votes DESC NULLS LAST, n.source ASC, n.news_id ASC
 LIMIT {{limit}} OFFSET {{offset}}
