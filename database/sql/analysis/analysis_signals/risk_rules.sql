-- ============================================================================
--  Risk RULES — the Signals Risks page's rule layer, modelled on the
--  signal tier's analysis_signals.signal_rules (rule_entry + a JSON
--  document + params) and on analysis_signals.valuation_rules (the
--  page's structural twin).
--  Table: analysis_signals.risk_rules
--    PK: (code, sec_type, risk_type, risk_sub_type)
--
--  A risk RULE is a (risk_type, risk_sub_type) pair — the page's TYPE
--  pick selects the family, the SUB TYPES under it are its rules. EVERY
--  RULE HAS A RISK CURVE: the document's `curve` names the series the
--  chart draws for the rule (which column of analysis_signals.risk it
--  reads, its unit and its chart axis). A type with several rules draws
--  several curves.
--
--  ROW GRAIN
--    code = '*'   — the GENERAL rule (written and rewritten by
--                   analysis.analysis_signals.risks on every run): the
--                   rule DOCUMENT (``rules``) + the rule's ``params``.
--    code = <sec> — a security's OWN params for the rule (params only,
--                   rules NULL). The grain allows it; it has NO WRITER
--                   under the forward-extremes evaluation — that
--                   evaluation is a FIXED definition carried in the
--                   general document (it adapts nothing) and the page
--                   carries NO parameter input (the Valuation
--                   precedent). The effective rule is the general
--                   document with the general params overridden by the
--                   code's.
--
--  risk_type     — static.label_dim 'risk_type' (0 margin / 1
--                  roof_floor_gap): WHICH risk measure the rule reads.
--  risk_sub_type — static.label_dim 'risk_sub_type' (0 balance /
--                  6..9 the range-position day ranges
--                  range_position_60d..range_position_504d / 2..5 the
--                  slope day ranges slope_60d..slope_504d): WHICH RULE
--                  under the type. `balance` is the margin type's EMA6
--                  balance-level curve, no parameter; sub_types 6..9
--                  are the roof_floor_gap type's close-in-range
--                  position day-range curves (2026-12-12; split to the
--                  day ranges 2026-12-13, user-directed "for
--                  Roof/Floor Gaps · range position, also split to
--                  60d, 120d, 252d and 504d to map Roof/Floor Gaps ·
--                  slope" — the single-window range_position = code 1
--                  retired), no parameter; sub_types 2..5 are the
--                  roof_floor_gap type's signed slope day-range gauges
--                  (2026-12-12), no parameter. Both families' codes
--                  ascend by window and map 1:1.
--  sec_type: static.label_dim 'sec_type' (0 etf / 1 index / 2 stock —
--  the roof_floor_gap scopes; 3 industry — BOTH types, margin on its
--  per-member-normalized balance curve + the gap family; 6 exchange —
--  margin only, the venue's official market-wide total; 2026-12-12,
--  user-directed "for analysis signals risk margin, only industry and
--  exchange are included, remove other scopes" — the margin type's two
--  scopes and no others).
--
--  THE SIDES (the Valuation cheap/expensive twin; user-directed
--  2026-12-11 "in analysis signals risks, the side is only named
--  high/low"): a rule's reading carries two SIDES — the generic
--  positional pair HIGH / LOW (the outer zones of the own-history
--  rank) — and the document's ``reading`` states what each end MEANS
--  (never inverted: the margin balance's HIGH end is the leveraged
--  side — the stock of leveraged longs is at its crowded top; the LOW
--  end the deleveraged side). A side is a READING, never a trigger:
--  risk does not trigger buy/sell.
--
--  ----------------------------------------------------------------------------
--  Table: analysis_signals.risk_rules
--
--  COLUMNS
--    rule_entry  TEXT — the rule's class name (the signal_rules
--                convention): RiskRule.
--    rules       JSONB — the rule document of a GENERAL row:
--                  risk_type / risk_sub_type — the rule's key;
--                  meaning  — the one-sentence knowledge line;
--                  curve    — THE RISK CURVE: {source: value |
--                             pct_rank (the analysis_signals.risk column
--                             it reads), unit, axis: left | right,
--                             label — the chart series name};
--                  reading  — which end of the curve is the leveraged
--                             side, stated never inverted (the margin
--                             balance: the HIGH end — a heavy balance
--                             is leveraged). A side is a READING, never
--                             a trigger: risk does not trigger buy/sell;
--                  evaluation — how the reading is TESTED: the
--                             FORWARD-EXTREMES evaluation behind
--                             analysis_signals.risk_performance {target:
--                             curve, benchmark: none (the balance level
--                             has no benchmark), change_unit: pct,
--                             stride: month_end, horizons_rows {1y: 252,
--                             2y: 504, 3y: 756, 5y: 1260}, zone_frac:
--                             each side's outer share of the own-history
--                             rank, expectation, measures, note} — per
--                             horizon the HIGH and the LOW each TARGET
--                             curve reached after the date, snapshotted
--                             at each month end;
--                  note     — a free-text remark.
--                NULL on a per-code row (it inherits the general
--                document).
--    params      JSONB — the rule's PARAMETERS in force. The page
--                carries no parameter input and the forward-extremes
--                evaluation adapts none (it is fixed in the document's
--                evaluation section). THE RULES SHIP WITH NONE: the
--                general row's params is {} — the margin rule is its
--                balance curve and nothing else.
--    updated_at  — the pipeline's nightly rewrite (general row).
--
--  POPULATION: analysis.analysis_signals.risks (the rules step writes
--  the GENERAL rows on every run; all INSERTs in Python per project
--  rule). No other writer yet.
-- ============================================================================

-- ----------------------------------------------------------------------------
--  Table: analysis_signals.risk_rules
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The risk rules of the Signals Risks page — one rule per (security type, risk type, risk sub type) with its document: the risk curve it draws (the margin balance level for the margin type; the roof/floor range position for the roof-floor-gap type), which end carries the rule's risk reading, and the forward-extremes evaluation that forecasts how high and how low each target curve goes over the next one to five years from each side.
-- tags: risk, 风险, risk rule, 风险规则, risk type, 风险类型, risk sub type, 风险子类型, risk curve, 风险曲线, margin, 融资, margin balance, 融资余额, leverage, 杠杆, leveraged, 杠杆化, deleveraged, 去杠杆, roof floor gap, 顶底缺口, range position, 区间位置, roof-pressed, 顶位, floor-tested, 底位, rule document, 规则文档, forward high, 前期高点, forward low, 前期低点, forecast, 预测, horizon, 周期

CREATE TABLE IF NOT EXISTS analysis_signals.risk_rules (
    sec_type       SMALLINT         NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock 3=industry
    code           TEXT             NOT NULL,  -- '*' = the GENERAL rule of the (sec_type, risk_type, risk_sub_type); else the security's own params
    risk_type      SMALLINT         NOT NULL,  -- label code (static.label_dim 'risk_type'): 0=margin
    risk_sub_type  SMALLINT         NOT NULL,  -- label code (static.label_dim 'risk_sub_type'): 0=balance

    -- The rule's class name (the signal_rules convention).
    rule_entry     TEXT             NOT NULL,
    -- The rule document (general rows); NULL on a per-code row.
    rules          JSONB,
    -- The rule's parameters in force; {} = none.
    params         JSONB        NOT NULL DEFAULT '{}'::jsonb,

    updated_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),

    CONSTRAINT pk_risk_rules PRIMARY KEY (code, sec_type, risk_type, risk_sub_type),
    CONSTRAINT chk_risk_rules_sec_type CHECK (sec_type IN (0, 1, 2, 3, 6)),
    -- the general row owns the document; a per-code row only its params
    CONSTRAINT chk_risk_rules_general_has_rules
        CHECK (code <> '*' OR rules IS NOT NULL),
    CONSTRAINT chk_risk_rules_code_has_no_rules
        CHECK (code = '*' OR rules IS NULL)
);

COMMENT ON TABLE  analysis_signals.risk_rules IS 'The rule layer of the Analysis Signals Risks page (2026-12-08), modelled on analysis_signals.valuation_rules / analysis_signals.signal_rules (rule_entry + a JSON document + params). A risk RULE is a (risk_type, risk_sub_type) pair — the page''s type pick selects the family, the sub types under it are its rules — and EVERY RULE HAS A RISK CURVE (the document''s curve names the analysis_signals.risk column it reads). Per GENERAL (sec_type, risk_type, risk_sub_type) row (code = ''*'') the rule document + its params, rewritten by analysis.analysis_signals.risks every run; a per-code row would carry a security''s own params only (the page has no parameter input; the forward-extremes evaluation adapts none, so no per-code writer exists). The rules ship with NO params. A rule''s reading carries two SIDES — the generic positional pair high / low, the outer zones of the own-history rank (the margin balance''s HIGH end is the leveraged reading) — readings, never buy/sell triggers.';
COMMENT ON COLUMN analysis_signals.risk_rules.sec_type       IS 'Security type as its static.label_dim (''sec_type'' domain) SMALLINT code: 0 = etf, 1 = index, 2 = stock, 3 = industry.';
COMMENT ON COLUMN analysis_signals.risk_rules.code           IS '''*'' = the GENERAL rule of the (sec_type, risk_type, risk_sub_type) — the pipeline owns it. Any other value = that security''s code (exact analysis_signals.risk key; stock codes keep their exchange suffix): the row carries the security''s own params only.';
COMMENT ON COLUMN analysis_signals.risk_rules.risk_type      IS 'The RISK TYPE as its static.label_dim (''risk_type'' domain) SMALLINT code — WHICH risk measure the rule reads: 0 = margin (the industry scope''s per-member-normalized balance curve), 1 = roof_floor_gap (the etf / index / stock / industry scopes). The page''s type pick.';
COMMENT ON COLUMN analysis_signals.risk_rules.risk_sub_type  IS 'The RISK SUB TYPE as its static.label_dim (''risk_sub_type'' domain) SMALLINT code — WHICH RULE under the risk type (one rule = one risk curve; since 2026-12-12 the curve grain IS the rule grain — analysis_signals.risk keys its rows by the same pair): 0 = balance (the margin type''s raw balance-level curve, no parameter), 6..9 = range_position_60d / range_position_120d / range_position_252d / range_position_504d (the roof_floor_gap type''s close-in-range position day-range curves — the 2026-12-13 split, user-directed "for Roof/Floor Gaps · range position, also split to 60d, 120d, 252d and 504d to map Roof/Floor Gaps · slope"; the single-window range_position = code 1 retired; no parameter), 2..5 = slope_60d / slope_120d / slope_252d / slope_504d (the roof_floor_gap type''s signed slope day-range gauges — the pace off the active extreme, percent per session, 2026-12-12 user-directed "under the Roof/Floor Gaps implement another sub type for slope, keep the current range position" then "the since extreme should have multiple days ... diff sub type rules per day range"; no parameter). A sub type is selected by its parent risk_type column.';
COMMENT ON COLUMN analysis_signals.risk_rules.rule_entry     IS 'The rule''s class name (the signal_rules convention): RiskRule.';
COMMENT ON COLUMN analysis_signals.risk_rules.rules          IS 'The rule document of a GENERAL row (JSON): risk_type / risk_sub_type (the key), meaning (the one-sentence knowledge line), curve (THE RISK CURVE: source = the analysis_signals.risk column it reads — value | pct_rank — plus unit, axis and the chart label), reading (which end of the curve carries the rule''s risk reading — for the margin balance the HIGH end: a heavy balance is leveraged; for the roof/floor gap the HIGH end, roof-pressed / floor-tested via the reading''s side_words; a side is a reading, never a trigger), evaluation (how the reading is tested — the forward-extremes evaluation behind analysis_signals.risk_performance: target curve, benchmark none, change_unit (pct for the margin rule, pp for the gap rule''s percentage-point position moves), stride month_end, horizons_rows {1y: 252, 2y: 504, 3y: 756, 5y: 1260}, zone_frac, expectation, measures, note), note. NULL on a per-code row (it inherits the general document).';
COMMENT ON COLUMN analysis_signals.risk_rules.params         IS 'The rule''s PARAMETERS in force (JSON). The page carries NO parameter input and the forward-extremes evaluation adapts none (it is fixed in the document''s evaluation section). THE RULES SHIP WITH NONE: the general row''s params is {}.';
COMMENT ON COLUMN analysis_signals.risk_rules.updated_at     IS 'Last write (the pipeline''s nightly rewrite for a general row).';
