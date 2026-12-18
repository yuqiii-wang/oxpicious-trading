-- ============================================================================
--  Table: text.keyword_taxonomy_state — the keyword taxonomy each news
--  source's in-scope articles were last tagged + extracted under
--
--  ONE row per source (text.news.source of the loader rows): the
--  KeywordTaxonomy.fingerprint() (builds/text/keywords.py — a sha256 over
--  the seeded vocabulary, the industry catalog's order / sector map and
--  the extraction-semantics version) under which a builds.text run
--  derived — or carried — EVERY in-scope article of that source. Stamped
--  by the run after its keyword write (TextUpsert.
--  store_keyword_fingerprints); only an unwindowed run stamps (a
--  --start-date / --end-date window re-derives part of a source's rows).
--
--  WHY: the change plan (builds.text.upsert.plan_article_writes) treats an
--  article with an unchanged word_count as unchanged — true of its
--  CONTENT, not of the taxonomy. A keyword seeded later (龙头, 散户, …)
--  never reached the articles stored before it: 9,038 stored articles
--  were stale on 2026-12-14, because the incremental build only
--  re-keywords new / changed articles. The stamp closes both ends: an
--  EQUAL stamp lets an unchanged article skip the extraction entirely
--  (its stored tags and keyword rows stand — the carried rows of
--  ArticleTagger); a MISSING or DIFFERENT one re-derives the source and
--  rewrites its keyword rows.
--
--  No row for a source = never stamped (a fresh install, or a source the
--  loaders stopped emitting): the build derives its rows, as it always
--  did before the table existed.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The keyword-taxonomy version each news source's article tags and keyword rows were derived under — the record that keeps stored keywords current with the seeded vocabulary.
-- tags: keywords, 关键词, taxonomy, 词库, version, 版本, news, 新闻


CREATE TABLE IF NOT EXISTS text.keyword_taxonomy_state (
    source       TEXT        NOT NULL,     -- text.news.source of the loader rows this stamp covers
    fingerprint  TEXT        NOT NULL,     -- KeywordTaxonomy.fingerprint() of that derivation
    stored_at    TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT pk_keyword_taxonomy_state PRIMARY KEY (source)
);

COMMENT ON TABLE text.keyword_taxonomy_state IS
  'Per news source, the keyword-taxonomy fingerprint under which a '
  'builds.text run last derived (or carried) every in-scope article of '
  'that source. An equal stamp lets an unchanged article keep its stored '
  'tags and keyword rows; a missing or different one re-derives the '
  'source and rewrites its keyword rows.';

COMMENT ON COLUMN text.keyword_taxonomy_state.source IS
  'text.news.source of the loader rows the stamp covers (zhihu, gov, '
  'pboc_omo, … and the ai_daily reference hits'' media names).';

COMMENT ON COLUMN text.keyword_taxonomy_state.fingerprint IS
  'KeywordTaxonomy.fingerprint() (builds/text/keywords.py): sha256 over '
  'the seeded vocabulary, the industry catalog''s order / sector map and '
  'the extraction-semantics version.';
