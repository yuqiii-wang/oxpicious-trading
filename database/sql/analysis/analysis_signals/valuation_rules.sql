-- ============================================================================
--  Valuation RULES — the Signals Valuation page's rule layer, modelled on
--  the signal tier's analysis_signals.signal_rules (rule_entry + a JSON
--  document + params).
--  Table: analysis_signals.valuation_rules
--    PK: (code, sec_type, valuation_type, valuation_sub_type)
--
--  A valuation RULE is a (valuation_type, valuation_sub_type) pair — the
--  page's TYPE pick selects the family, the SUB TYPES under it are its
--  rules. EVERY RULE HAS A VALUATION CURVE: the document's `curve` names
--  the series the chart draws for the rule (which column of
--  analysis_signals.valuation it reads, its unit and its chart axis). A type with
--  several rules draws several curves.
--
--  ROW GRAIN
--    code = '*'   — the GENERAL rule (written and rewritten by
--                   analysis.analysis_signals.valuation on every run): the rule DOCUMENT
--                   (``rules``) + the rule's ``params``.
--    code = <sec> — a security's OWN params for the rule (params only,
--                   rules NULL). The grain allows it; it has NO WRITER
--                   under the forward-extremes evaluation — that
--                   evaluation is a FIXED definition carried in the
--                   general document (it adapts nothing) and the page
--                   carries NO parameter input (2026-12-06, user-
--                   directed). The effective rule is the general
--                   document with the general params overridden by the
--                   code's.
--
--  valuation_type     — static.label_dim 'valuation_type' (0 pe / 1
--                   spread_treasury / 2 spread_policy): WHICH valuation
--                   measure the rule reads.
--  valuation_sub_type — static.label_dim 'valuation_sub_type' (0 level):
--                   WHICH RULE under the type. `level` is the type's raw
--                   level curve, no parameter.
--  sec_type: static.label_dim 'sec_type' (0 etf / 1 index / 2 stock /
--  3 industry / 4 debt — the debt code is a '<curve>_<tenor>' series).
--
--  ----------------------------------------------------------------------------
--  Table: analysis_signals.valuation_rules
--
--  COLUMNS
--    rule_entry  TEXT — the rule's class name (the signal_rules
--                convention): ValuationRule.
--    rules       JSONB — the rule document of a GENERAL row:
--                  valuation_type / valuation_sub_type — the rule's key;
--                  meaning   — the one-sentence knowledge line;
--                  curve     — THE VALUATION CURVE: {source: value |
--                              pct_rank (the analysis_signals.valuation column
--                              it reads), unit, axis: left | right,
--                              label — the chart series name};
--                  reading   — which end of the curve is cheap, stated
--                              never inverted (PE: the low end; the debt
--                              spreads: the HIGH end — a wide spread is
--                              the bond cheap). A side is a READING,
--                              never a trigger: valuation does not
--                              trigger buy/sell;
--                  evaluation — how the reading is TESTED: the
--                              FORWARD-EXTREMES evaluation behind
--                              analysis_signals.valuation_performance {target:
--                              curve, benchmark: none | treasury |
--                              policy (the two modes — a PE level with
--                              no benchmark, a spread that already
--                              carries its benchmark offset — evaluated
--                              alike), change_unit: pct | bp, stride:
--                              month_end, horizons_rows {1y: 252,
--                              2y: 504, 3y: 756, 5y: 1260},
--                              zone_frac: each side's outer share of
--                              the own-history rank, expectation,
--                              measures, note} — per horizon the HIGH
--                              and the LOW the rule's OWN CURVE reached
--                              after each side's entries, snapshotted
--                              at each month end;
--                  note      — a free-text remark.
--                NULL on a per-code row (it inherits the general
--                document).
--    params      JSONB — the rule's PARAMETERS in force. The page carries
--                no parameter input and the forward-extremes evaluation
--                adapts none (it is fixed in the document's evaluation
--                section). AS A START THE RULES SHIP WITH NONE: the
--                general row's params is {} (2026-12-06, user-directed
--                "for typical PE valuation, just set none param as a
--                start") — the PE rule is its level curve and nothing
--                else.
--    updated_at  — the pipeline's nightly rewrite (general row).
--
--  POPULATION: analysis.analysis_signals.valuation (the rules step writes the GENERAL
--  rows on every run; all INSERTs in Python per project rule). No other
--  writer yet.
-- ============================================================================

-- ----------------------------------------------------------------------------
--  Table: analysis_signals.valuation_rules
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The valuation rules of the Signals Valuation page — one rule per (security type, valuation type, valuation sub type) with its document: the valuation curve it draws, which end reads cheap, and the forward-extremes evaluation that forecasts how high and how low the curve itself (the PE, or a bond yield spread already measured against its benchmark) goes over the next one to five years from each side.
-- tags: valuation, 估值, valuation rule, 估值规则, valuation type, 估值类型, valuation sub type, 估值子类型, valuation curve, 估值曲线, pe, 市盈率, spread, 利差, rule document, 规则文档, cheap, 便宜, expensive, 昂贵, forward high, 前期高点, forward low, 前期低点, forecast, 预测, horizon, 周期

CREATE TABLE IF NOT EXISTS analysis_signals.valuation_rules (
    sec_type           SMALLINT         NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock 3=industry 4=debt
    code               TEXT             NOT NULL,  -- '*' = the GENERAL rule of the (sec_type, valuation_type, valuation_sub_type); else the security's own params
    valuation_type     SMALLINT         NOT NULL,  -- label code (static.label_dim 'valuation_type'): 0=pe 1=spread_treasury 2=spread_policy
    valuation_sub_type SMALLINT         NOT NULL,  -- label code (static.label_dim 'valuation_sub_type'): 0=level

    -- The rule's class name (the signal_rules convention).
    rule_entry         TEXT             NOT NULL,
    -- The rule document (general rows); NULL on a per-code row.
    rules              JSONB,
    -- The rule's parameters in force; {} = none.
    params             JSONB        NOT NULL DEFAULT '{}'::jsonb,

    updated_at         TIMESTAMPTZ  NOT NULL DEFAULT now(),

    CONSTRAINT pk_valuation_rules PRIMARY KEY (code, sec_type, valuation_type, valuation_sub_type),
    CONSTRAINT chk_valuation_rules_sec_type CHECK (sec_type IN (0, 1, 2, 3, 4)),
    -- the general row owns the document; a per-code row only its params
    CONSTRAINT chk_valuation_rules_general_has_rules
        CHECK (code <> '*' OR rules IS NOT NULL),
    CONSTRAINT chk_valuation_rules_code_has_no_rules
        CHECK (code = '*' OR rules IS NULL)
);

COMMENT ON TABLE  analysis_signals.valuation_rules IS 'The rule layer of the Analysis Signals Valuation page (2026-12-06), modelled on analysis_signals.signal_rules (rule_entry + a JSON document + params). A valuation RULE is a (valuation_type, valuation_sub_type) pair — the page''s type pick selects the family, the sub types under it are its rules — and EVERY RULE HAS A VALUATION CURVE (the document''s curve names the analysis_signals.valuation column it reads). Per GENERAL (sec_type, valuation_type, valuation_sub_type) row (code = ''*'') the rule document + its params, rewritten by analysis.analysis_signals.valuation every run; a per-code row would carry a security''s own params only (the page has no parameter input; the forward-extremes evaluation adapts none, so no per-code writer exists). The rules ship with NO params as a start.';
COMMENT ON COLUMN analysis_signals.valuation_rules.sec_type            IS 'Security type as its static.label_dim (''sec_type'' domain) SMALLINT code: 0 = etf, 1 = index, 2 = stock, 3 = industry, 4 = debt (the ''<curve>_<tenor>'' series).';
COMMENT ON COLUMN analysis_signals.valuation_rules.code               IS '''*'' = the GENERAL rule of the (sec_type, valuation_type, valuation_sub_type) — the pipeline owns it. Any other value = that security''s code (exact analysis_signals.valuation key; stock codes keep their exchange suffix): the row carries the security''s own params only.';
COMMENT ON COLUMN analysis_signals.valuation_rules.valuation_type     IS 'The VALUATION TYPE as its static.label_dim (''valuation_type'' domain) SMALLINT code — WHICH valuation measure the rule reads: 0 = pe, 1 = spread_treasury, 2 = spread_policy. The page''s type pick.';
COMMENT ON COLUMN analysis_signals.valuation_rules.valuation_sub_type IS 'The VALUATION SUB TYPE as its static.label_dim (''valuation_sub_type'' domain) SMALLINT code — WHICH RULE under the valuation type (one rule = one valuation curve): 0 = level (the type''s raw level curve, no parameter). A sub type is selected by its parent valuation_type column.';
COMMENT ON COLUMN analysis_signals.valuation_rules.rule_entry          IS 'The rule''s class name (the signal_rules convention): ValuationRule.';
COMMENT ON COLUMN analysis_signals.valuation_rules.rules               IS 'The rule document of a GENERAL row (JSON): valuation_type / valuation_sub_type (the key), meaning (the one-sentence knowledge line), curve (THE VALUATION CURVE: source = the analysis_signals.valuation column it reads — value | pct_rank — plus unit, axis and the chart label), reading (which end of the curve is cheap — low for PE, HIGH for the debt spreads: a wide spread is the bond cheap; a side is a reading, never a trigger), evaluation (how the reading is tested — the forward-extremes evaluation behind analysis_signals.valuation_performance: target curve — the rule''s OWN curve is the target, never the price or an underlying yield curve; benchmark none | treasury | policy, the two modes evaluated alike; change_unit pct | bp; stride month_end; horizons_rows {1y: 252, 2y: 504, 3y: 756, 5y: 1260}; zone_frac; expectation; measures; note), note. NULL on a per-code row (it inherits the general document).';
COMMENT ON COLUMN analysis_signals.valuation_rules.params              IS 'The rule''s PARAMETERS in force (JSON). The page carries NO parameter input and the forward-extremes evaluation adapts none (it is fixed in the document''s evaluation section). AS A START THE RULES SHIP WITH NONE: the general row''s params is {} (2026-12-06, user-directed).';
COMMENT ON COLUMN analysis_signals.valuation_rules.updated_at          IS 'Last write (the pipeline''s nightly rewrite for a general row).';
