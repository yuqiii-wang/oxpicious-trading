-- ----------------------------------------------------------------------------
--  Signal-family DOCS — the analysis_signals knowledge documents, in
--  the STATIC schema (static = the seeded reference data layer: rows
--  land only via these SQL files, never via a pipeline writer).
--
--  The family knowledge of the rules tier: previously a JSONB
--  `document` column on analysis_signals.signal_rules —
--  byte-identical within a family, so it normalized out — then briefly
--  the engines' static template JSONs; since 2026-10-15 the DB rows
--  seeded HERE are the record of record (table static.signal_rules_
--  docs since the 2026-10-27 rename from static.analysis_signal_docs;
--  the seed dir moved static/analysis_signal_docs/ → static/
--  signal_rules/ the same day).
--
--  ONE row per signal family (static.label_dim 'signal_type'): the
--  knowledge document the rules API serves with every rule cell —
--  {sub_signals{<sub_type>: {meaning, trigger}}} ONLY (pruned
--  2026-10-27 to the fields the rules panel actually renders). The
--  per-cell measured evidence is NOT here (rule_params carries it);
--  the docs change by code-reviewed edits to the seed files, then
--  re-apply.
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The signal-family knowledge documents — one business document per signal family, served with every rule cell.
-- tags: signal rules, 信号规则, knowledge docs, 知识文档, family guide, 家族说明, reference, 参考

CREATE SCHEMA IF NOT EXISTS static;

DROP TABLE IF EXISTS static.signal_rules_docs CASCADE;

CREATE TABLE static.signal_rules_docs (
    signal_type SMALLINT     NOT NULL,  -- label code (static.label_dim 'signal_type'): 0=mov_rsi 1=bollinger 2=ma_cross 5=momentum 6=rf_break 7=hedge_pairs 9=rebound 10=macd 11=crowdedness (3=options_wall / 4=options_vix RECLAIMED 2026-12-15 by the options -> underlying study's re-designed families)
    document    JSONB        NOT NULL,  -- the family knowledge document (the seed files' JSONB, verbatim)
    updated_at  TIMESTAMP    NOT NULL,  -- the document's own content revision (hand-set in the seed files)

    CONSTRAINT pk_signal_rules_docs PRIMARY KEY (signal_type)
);

COMMENT ON SCHEMA static IS 'Seeded reference data — static vocabularies and knowledge documents whose rows land ONLY via the SQL seed files under database/sql/static/ (never via a pipeline writer); re-apply a seed file to refresh its rows.';
COMMENT ON TABLE  static.signal_rules_docs IS 'Signal-family knowledge documents — one JSONB per signal_type family, served by the rules API with every analysis_signals.signal_rules cell. Seeded (and re-seeded) from database/sql/static/signal_rules/ — the seed files are the source of record; never hand-UPDATE the rows.';
COMMENT ON COLUMN static.signal_rules_docs.signal_type IS 'The family, as its static.label_dim (''signal_type'') SMALLINT code: 0=mov_rsi 1=bollinger 2=ma_cross 5=momentum 6=rf_break 7=hedge_pairs 9=rebound 10=macd 11=crowdedness (codes 3/4 = options_wall / options_vix, RECLAIMED 2026-12-15 by the options -> underlying study).';
COMMENT ON COLUMN static.signal_rules_docs.document IS 'The knowledge document: {sub_signals{<sub_type>: {meaning, trigger}}} — the only fields the rules panel renders (pruned 2026-10-27; the retired name/description/condition/sources/principles/action/params nothing read).';
COMMENT ON COLUMN static.signal_rules_docs.updated_at IS 'The document content revision (hand-set in the seed files, NOT a write stamp — rows change only via the seed files).';
