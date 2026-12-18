-- ============================================================================
--  Trends & Regimes RULES — the Trends & Regimes page's rule layer,
--  modelled on the Valuation page's analysis_signals.valuation_rules
--  (rule_entry + a JSON document + params; 2026-12-14; the tier renamed
--  from 'metadata' 2026-12-16).
--  Table: analysis_signals.trend_regimes_rules
--    PK: (code, sec_type, trend_regime_type, trend_regime_sub_type)
--
--  The page DESCRIBES THE DAY SIGNAL META: the per-(security, day) CONTEXT
--  states every signal rule cell splits on or reads beside its trigger —
--  the price trend, the market regime, the MA-chain alignment. A
--  trend-regime RULE is a (trend_regime_type, trend_regime_sub_type)
--  pair — the page's TYPE pick selects the family, the SUB TYPES under it
--  are its rules — and EVERY RULE HAS AN UNDERLYING: the document's
--  ``underlying`` names the EXISTING store the rule displays (the table,
--  the state column, the static.label_dim domain its SMALLINT code decodes
--  through). THE DATA IS IMPORTED, NEVER RECOMPUTED (user-directed
--  2026-12-14 "both have existing data in DB, import them as the
--  underlying to display, no duplicate computation"): this tier owns NO
--  substrate table of its own — the page reads the owning pipelines'
--  tables straight through the API's sql views, and the only thing
--  written here is the rule DOCUMENT.
--
--  ROW GRAIN
--    code = '*'   — the GENERAL rule (written and rewritten by
--                   analysis.analysis_signals.trend_regimes on every run):
--                   the rule DOCUMENT (``rules``) + the rule's ``params``.
--    code = <sec> — a security's OWN params for the rule (params only,
--                   rules NULL). The grain allows it; it has NO WRITER —
--                   a trend-regime rule adapts no parameter.
--
--  trend_regime_type     — static.label_dim 'trend_regime_type' (0
--                   trend_regimes / 1 ma_chain_alignment): WHICH day-meta
--                   family the rule reads.
--  trend_regime_sub_type — static.label_dim 'trend_regime_sub_type' (0
--                   trend / 1 regime / 2 alignment): WHICH RULE under the
--                   type — one rule per underlying day-state store.
--  sec_type: static.label_dim 'sec_type' (0 etf / 1 index / 2 stock /
--  3 industry). The industry scope carries no `trend` rule (analysis.
--  trend_days holds no industry rows) — the registry states which sub
--  types each scope carries.
--
--  ----------------------------------------------------------------------------
--  Table: analysis_signals.trend_regimes_rules
--
--  COLUMNS
--    rule_entry  TEXT — the rule's class name (the signal_rules
--                convention): TrendRegimeRule.
--    rules       JSONB — the rule document of a GENERAL row:
--                  trend_regime_type / trend_regime_sub_type — the rule's
--                  key;
--                  meaning     — the one-sentence knowledge line;
--                  underlying  — THE UNDERLYING the rule displays:
--                                {table, column, label_domain (the
--                                static.label_dim domain the state code
--                                decodes through), label (the chart series
--                                name), evidence: the companion columns
--                                shown beside the state (the regime's
--                                vol_z / amt_z; the alignment's score)};
--                  reading     — the day STATES the column takes: one
--                                {code, label, meaning} per state. A state
--                                is a day CONTEXT, never a trigger — the
--                                trend-regime rules fire nothing;
--                  evaluation  — how the rule is READ on the page: the
--                                stored states themselves (imported —
--                                nothing measured here): the latest day's
--                                state, its run (the traded days it has
--                                held), each state's share of the days,
--                                and the history as contiguous same-state
--                                runs;
--                  note      — a free-text remark.
--                NULL on a per-code row (it inherits the general
--                document).
--    params      JSONB — the rule's PARAMETERS in force; {} = none (a
--                trend-regime rule adapts nothing).
--    updated_at  — the pipeline's rewrite (general row).
--
--  POPULATION: analysis.analysis_signals.trend_regimes (the rules step
--  writes the GENERAL rows on every run and purges the general rows of
--  combos its registry no longer carries; all INSERTs in Python per
--  project rule).
-- ============================================================================

-- ----------------------------------------------------------------------------
--  Table: analysis_signals.trend_regimes_rules
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The trend-regime rules of the Trends & Regimes page — one rule per (security type, trend-regime type, trend-regime sub type) describing a day's signal context: the price trend state, the market regime and the five-leg moving-average chain alignment, each naming the existing store it displays and what each state means.
-- tags: trend regimes, 趋势状态, day context, 日度状态, context, 背景状态, trend, 趋势, regime, 市场状态, market regime, ma chain alignment, 均线排列, 多头排列, 空头排列, alignment, 排列, rule document, 规则文档

CREATE TABLE IF NOT EXISTS analysis_signals.trend_regimes_rules (
    sec_type               SMALLINT         NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock 3=industry
    code                   TEXT             NOT NULL,  -- '*' = the GENERAL rule of the (sec_type, trend_regime_type, trend_regime_sub_type); else the security's own params
    trend_regime_type      SMALLINT         NOT NULL,  -- label code (static.label_dim 'trend_regime_type'): 0=trend_regimes 1=ma_chain_alignment
    trend_regime_sub_type  SMALLINT         NOT NULL,  -- label code (static.label_dim 'trend_regime_sub_type'): 0=trend 1=regime 2=alignment

    -- The rule's class name (the signal_rules convention).
    rule_entry             TEXT             NOT NULL,
    -- The rule document (general rows); NULL on a per-code row.
    rules                  JSONB,
    -- The rule's parameters in force; {} = none.
    params                 JSONB        NOT NULL DEFAULT '{}'::jsonb,

    updated_at             TIMESTAMPTZ  NOT NULL DEFAULT now(),

    CONSTRAINT pk_trend_regimes_rules PRIMARY KEY (code, sec_type, trend_regime_type, trend_regime_sub_type),
    CONSTRAINT chk_trend_regimes_rules_sec_type CHECK (sec_type IN (0, 1, 2, 3)),
    -- the general row owns the document; a per-code row only its params
    CONSTRAINT chk_trend_regimes_rules_general_has_rules
        CHECK (code <> '*' OR rules IS NOT NULL),
    CONSTRAINT chk_trend_regimes_rules_code_has_no_rules
        CHECK (code = '*' OR rules IS NULL)
);

COMMENT ON TABLE  analysis_signals.trend_regimes_rules IS 'The rule layer of the Analysis Signals Trends & Regimes page (2026-12-14; the tier renamed from ''metadata'' 2026-12-16), modelled on analysis_signals.valuation_rules (rule_entry + a JSON document + params). The page DESCRIBES THE DAY SIGNAL META — the per-(security, day) context states the signal rules split on or read beside their trigger. A trend-regime RULE is a (trend_regime_type, trend_regime_sub_type) pair — the page''s type pick selects the family, the sub types under it are its rules — and EVERY RULE HAS AN UNDERLYING: the document names the EXISTING store the rule displays (analysis.trend_days, stats.market_regimes, analysis.mov_ave_spreads_detail). THE DATA IS IMPORTED, NEVER RECOMPUTED: this tier owns no substrate table — the page reads the owning pipelines'' tables through the API''s sql views; the rule documents are the only write. Per GENERAL (sec_type, trend_regime_type, trend_regime_sub_type) row (code = ''*'') the rule document + its params ({} — a trend-regime rule adapts nothing), rewritten by analysis.analysis_signals.trend_regimes every run; a per-code row would carry a security''s own params only (no writer exists).';
COMMENT ON COLUMN analysis_signals.trend_regimes_rules.sec_type           IS 'Security type as its static.label_dim (''sec_type'' domain) SMALLINT code: 0 = etf, 1 = index, 2 = stock, 3 = industry (the industry scope carries no trend rule — analysis.trend_days holds no industry rows).';
COMMENT ON COLUMN analysis_signals.trend_regimes_rules.code              IS '''*'' = the GENERAL rule of the (sec_type, trend_regime_type, trend_regime_sub_type) — the pipeline owns it. Any other value = that security''s code (the underlying''s stored key; stock codes keep their exchange suffix): the row carries the security''s own params only.';
COMMENT ON COLUMN analysis_signals.trend_regimes_rules.trend_regime_type     IS 'The TREND REGIME TYPE as its static.label_dim (''trend_regime_type'' domain) SMALLINT code — WHICH day-meta family the rule reads: 0 = trend_regimes (the price trend + the market regime), 1 = ma_chain_alignment (the five-leg MA-chain alignment). The page''s type pick.';
COMMENT ON COLUMN analysis_signals.trend_regimes_rules.trend_regime_sub_type IS 'The TREND REGIME SUB TYPE as its static.label_dim (''trend_regime_sub_type'' domain) SMALLINT code — WHICH RULE under the trend-regime type (one rule = one underlying day-state store): 0 = trend (analysis.trend_days.trend), 1 = regime (stats.market_regimes.regime), 2 = alignment (analysis.mov_ave_spreads_detail.alignment_state). A sub type is selected by its parent trend_regime_type column.';
COMMENT ON COLUMN analysis_signals.trend_regimes_rules.rule_entry          IS 'The rule''s class name (the signal_rules convention): TrendRegimeRule.';
COMMENT ON COLUMN analysis_signals.trend_regimes_rules.rules               IS 'The rule document of a GENERAL row (JSON): trend_regime_type / trend_regime_sub_type (the key), meaning (the one-sentence knowledge line), underlying (THE UNDERLYING the rule displays, imported never recomputed: table, column, label_domain — the static.label_dim domain the state code decodes through — label, the companion evidence columns), reading (the day STATES the column takes, one {code, label, meaning} each — a state is a day CONTEXT, never a trigger: the trend-regime rules fire nothing), evaluation (how the rule is read on the page — the stored states themselves: the latest day''s state, its run, each state''s share of the days, the history as contiguous same-state runs), note. NULL on a per-code row (it inherits the general document).';
COMMENT ON COLUMN analysis_signals.trend_regimes_rules.params              IS 'The rule''s PARAMETERS in force (JSON). A trend-regime rule adapts no parameter — the general row''s params is {}.';
COMMENT ON COLUMN analysis_signals.trend_regimes_rules.updated_at          IS 'Last write (the pipeline''s rewrite for a general row).';
