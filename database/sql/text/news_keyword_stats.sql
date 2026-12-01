-- ============================================================================
--  View: text.news_keyword_stats — the keyword corpus stats at KEYWORD grain
--
--  ONE row per keyword of text.news_keywords: doc_freq = the number of
--  articles containing the keyword, idf = ln(1 + N / doc_freq) with N = the
--  corpus article count (text.news rows). Computed from the keyword rows on
--  read — always exact, nothing to maintain.
--
--  WHY A VIEW (2026-11-27): both stats used to be duplicated on EVERY row
--  of text.news_keywords and rewritten by builds.text. A keyword-level
--  value at row grain means one new article rewrites every row of each
--  keyword it mentions (271k of 436k rows for 19 new articles; the whole
--  table on a big day) — and no reader used the per-row columns. The view
--  answers the same question from the same rows for one GROUP BY over the
--  keyword table (order 10^5–10^6 rows, a few hundred ms).
--
--  Read it keyword-first: WHERE keyword = ANY(...) — do not join it to
--  text.news_keywords per row (it aggregates that table).
--
--  Its knowledge-graph 'view' entity is the ns0 hand seed
--  (database/sql/llm/static/knowledge_graphs/db_semantics/
--  15_text_corpus_static.sql): the DDL-banner corpus rule reads CREATE
--  TABLE files only.
-- ============================================================================

-- Re-apply = CREATE OR REPLACE: a view definition change never propagates
-- through IF NOT EXISTS.
CREATE OR REPLACE VIEW text.news_keyword_stats AS
SELECT k.keyword,
       count(*)::int                                               AS doc_freq,
       round((ln(1 + n.n_articles::float8 / count(*)))::numeric, 6) AS idf
FROM text.news_keywords k
CROSS JOIN (SELECT count(*) AS n_articles FROM text.news) n
GROUP BY k.keyword, n.n_articles;

COMMENT ON VIEW text.news_keyword_stats IS
  'The keyword corpus stats at keyword grain: per keyword the number of '
  'articles containing it (doc_freq) and its inverse document frequency '
  'ln(1 + N / doc_freq) over the text.news article count N. Computed from '
  'text.news_keywords on read — always exact, nothing to maintain. The '
  'former per-row doc_freq / idf columns of text.news_keywords (dropped '
  '2026-11-27): a keyword-level value at row grain made every new article '
  'rewrite each mentioned keyword''s rows.';

COMMENT ON COLUMN text.news_keyword_stats.keyword IS
  'The keyword — the text.news_keywords vocabulary (one row per keyword).';

COMMENT ON COLUMN text.news_keyword_stats.doc_freq IS
  'Document frequency of the keyword: number of articles containing it '
  '(COUNT(*) over the keyword''s text.news_keywords rows).';

COMMENT ON COLUMN text.news_keyword_stats.idf IS
  'Inverse document frequency ln(1 + N / doc_freq), N = total article count '
  '(text.news rows); higher = rarer / more significant keyword.';
