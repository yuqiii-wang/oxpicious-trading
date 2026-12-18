-- ----------------------------------------------------------------------------
--  Signal RULES — the family knowledge + the self-adaptive params tier
--  (the redesign's centerpiece, 2026-10-14: signal_thresholds /
--  signal_curves were RETIRED — this table replaces them).
--
--  ONE row per rule CELL: (code, sec_type, signal_type, signal_sub_type,
--  trend, regime_state, action, is_in_portfolio — the PK member since
--  2026-10-23: a portfolio-sourced variant of an existing rule is a
--  SEPARATE row, never an overwrite of the standalone one; is_valid
--  joined the PK 2026-11-18 — the negative-confidence tier is
--  INDEPENDENT of the positive one, so a REJECT cell's verdict row
--  (is_valid FALSE, the REAL action, engines/reject.py) registers under
--  its own identity, never sharing a positive row's slot). The SAME cell
--  key selects which rule
--  fires on a given day when history is replayed (the day's own trend /
--  regime choose the row), which is why rule_params are prepared PER PK
--  — different codes, and the same code in different trends, measure
--  asymmetric populations and get DIFFERENT prepared parameters.
--
--  is_compounding joined the PK 2026-12-15 (user-directed, the co-fire
--  study of the same day: same-side co-occurrence COMPOUNDS — the
--  fired day-sides carrying n detection families measure a monotonely
--  steeper forward blend than a lone family's, 7 of 7 years, inside
--  every market-breadth band; opposite-side co-fires CANCEL — a
--  trigger measured with an opposite-side signal present is worse in
--  26 of 28 family-sides): TRUE = the CO-FIRE TWIN of a standalone
--  trading cell — the SAME rule (same key, same rule_params bar /
--  episode definition) whose population is the plain cell's triggers
--  on the (code, date) day-sides where at least one OTHER detection
--  family fires the SAME side. The twin exists only beside an
--  is_valid TRUE standalone-tier plain cell; its is_valid is its OWN
--  gate verdict on the co-fire population (the same dir_ave bar + the
--  pooled tier); it has NO history_signals rows (its events are the
--  plain cell's on the co-fire day-sides — the event tables are
--  untouched) but its OWN dated snapshots in
--  history_signal_performance under the same flag. FALSE = the plain
--  cell (every trigger of the rule — every row before 2026-12-15).
--  The trading set is the FALSE rows: the live active set, the
--  forecast's active cells and the family wipes / freshness probes
--  exclude the twins (a twin is an EVIDENCE variant, never a second
--  fire of the same trigger). Written by the compounding pass
--  (analysis/analysis_signals/compounding) after the family loop.
--  THE PAIR RULES (same day, user-directed "show the rule name as
--  <signal-1> + <signal-2>, e.g., RSI + MA Cross"): which family
--  actually compounds with the cell is the PAIR grain — the twin's
--  evidence block (rule_params.compounding.pairs, version 2) carries
--  one entry per partner family whose own same-side population with
--  the cell clears the side's sample floor: the cell's triggers on the
--  day-sides THAT family fired (whatever else fired), judged by the
--  cell's own bar (+ the pooled tier on buys), the cell's triggers
--  WITHOUT the family as the comparison. The PK keeps ONE compounding
--  variant per cell, so a pair is EVIDENCE of its twin, never a second
--  rule row — the Short-Term Movs compounding filter lists them as the
--  "<signal-1> + <signal-2>" rules.
--
--  Columns:
--    - is_valid the per-cell GATE VERDICT (2026-10-16), a PK member
--                 since 2026-11-18: TRUE when
--                 the cell's measured FUTURE RETURNS cleared its side's
--                 dir_ave bar (buy >= 0.25% / sell >= 0%) — the same
--                 boolean as rule_params.gate.passed, denormalized for
--                 SQL filters; negative-future-return evidence is
--                 DISCOURAGED: it can never carry is_valid (measured-out
--                 cells do not emit at all). Since 2026-10-19 the sample
--                 floor is NOT part of the verdict — a cell under its
--                 floor trades at the starvation confidence scale
--                 (min(n/floor, 1), recomputed by readers from the
--                 latest snapshot's n_episodes + the rule's
--                 gate.sample_floor) and keeps is_valid TRUE. FALSE =
--                 observational (the ungated VRP twin only, action
--                 wait) — never trades, never fires live; since
--                 2026-11-16 FALSE with a REAL action = the REJECT
--                 tier's verdict (engines/reject.py: the cell's best
--                 candidate measured below the deep-negative bar) —
--                 that row registers the negative confidence
--                 INDEPENDENTLY (negative-bp history + live rows), the
--                 reason the flag joined the PK.
--    - rule_entry the engine ENTRY that runs the rule — the RuleEntry
--                 subclass name in
--                 analysis/analysis_signals/engines/signal_families/
--                 (e.g. "MaCrossGdepthEntry"); the class implements the
--                 detection logic, this column is how a row finds its
--                 runner.
--    - rule_params the CONSTANT rule definition (JSONB), prepared by
--                 the engine for THIS cell: the breach bar def (per-code
--                 percentile / fixed sigma / gap pct per family
--                 semantics), the episode merge K, the reentry flags,
--                 the gate BAR constants (min_pct + sample_floor + the
--                 observational ungated designation) and the confidence
--                 SCALE (depth_factor + depth_cap). The BOOSTED-VARIANT
--                 cells additionally name their axes at the top level
--                 (pe_boosted / ohlcv_boosted true — 2026-10-27,
--                 user-directed "update rule params if ohlcv and pe is
--                 used to boost") beside the row's PK columns, with the
--                 gate CONDITIONS nested under
--                 bar_def.pe_gate / bar_def.ohlcv_gate; the plain
--                 population carries no axis keys. Generated by the
--                 engine, never hand-typed. The MEASURED / changeable
--                 items (the evidence measure block, the pooled
--                 evidence tier, the gate verdict, the confidence BASE
--                 = the measured dir_ave, the ohlcv boost conf) moved
--                 to analysis_signals.history_signal_performance as
--                 dated daily snapshots (the 2026-10-19 split) — the
--                 rules API re-merges the latest snapshot at the read
--                 boundary.
--
--  The FAMILY KNOWLEDGE document ({sub_signals{<sub_type>: {meaning,
--  trigger}}} since the 2026-10-27 prune) is NOT stored here — it
--  is byte-identical within a family, so it lives ONE row per family
--  in static.signal_rules_docs, seeded from
--  database/sql/static/signal_rules/ (dropped from this table
--  2026-10-15; renamed from static.analysis_signal_docs 2026-10-27);
--  the rules API joins it per family at the read boundary.
--
--  A rules row is current-state (created_at, no window columns): the
--  engine re-measures and upserts the cell each run.
--
--  signal_rule_id (2026-10-18): the row's SURROGATE ID from
--  signal_rule_id_seq — the id portfolio_signal_rules (03) groups
--  through its signal_rule_ids BIGINT[] arrays (a group's array
--  finds its rules via = ANY(ids)). The rules tier is current-state
--  (the family's scope is wiped and re-inserted every run), so an id
--  identifies a rule ROW EMISSION, not the cell across runs — the
--  pipeline draws fresh ids per run and rewrites the portfolio
--  groups in the same run (see run.py). NOT a PK member: a
--  partitioned table can carry a UNIQUE constraint only on column
--  sets containing the partition key, so the id's uniqueness rides
--  the sequence.
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The constant signal-rule cells — one row per code, config, trend, regime, action, gate verdict and compounding variant whose thresholds the history replay and live tier test against; a REJECT verdict registers as its own row beside the positive one; a COMPOUNDING twin (is_compounding TRUE) registers beside a valid plain cell as the same rule restricted to the day-sides where another family fires the same side; all ten detection families' cells including the macd cross (macd_cross_up/dn) and ma_cross price-vs-MA cells.
-- tags: signal rules, 信号规则, thresholds, 阈值, rule cells, 规则单元, reference, 参考, macd, ma_cross, cross, 金叉, 死叉, 技术信号, crossover, bollinger, mov_rsi, reject, 否决, gate verdict, 门控判定, compounding, 共振, co-fire, confluence, 同日共振

DROP TABLE IF EXISTS analysis_signals.signal_rules CASCADE;
DROP SEQUENCE IF EXISTS analysis_signals.signal_rule_id_seq;

CREATE SEQUENCE analysis_signals.signal_rule_id_seq;

CREATE TABLE analysis_signals.signal_rules (
    code            TEXT         NOT NULL,  -- ticker (etf "510050" / index "000300" / stock)
    sec_type        SMALLINT     NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock
    signal_type     SMALLINT     NOT NULL,  -- label code (static.label_dim 'signal_type'): 0=mov_rsi 1=bollinger 2=ma_cross 5=momentum (3=options_wall / 4=options_vix — the options → underlying families re-instated 2026-12-15) — the detection family
    signal_sub_type SMALLINT     NOT NULL,  -- the family config grid as its static.label_dim ('signal_sub_type') SMALLINT code (e.g. 401 'rsi14_2pct' / 801 'boll20_2p5std' / 2401 'ma120_g5pct')
    trend           SMALLINT     NOT NULL,  -- label code (static.label_dim 'trend'): 0 top | 1 bottom | 2 rise | 3 fall | 4 all (POOLED — the sparse non-trend-split families' stamp) | 5 unknown — the code's own trend classification in force for the cell (rise/fall = the RSI re-entry episodes since 2026-10-15)
    regime_state    SMALLINT     NOT NULL DEFAULT 0,  -- label code (static.label_dim 'regime'): 0 calm / 1 hot / 2 panic / 3 quiet / 4 all (pooled — regime-free families stamp 4)
    action          SMALLINT     NOT NULL,  -- label code (static.label_dim 'action'): 0 buy | 1 sell | 2 wait — the rule's conclusion (2 = observational only since 2026-10-19: the ungated VRP-declined twin; the sample-STARVED wait era ended — under-floor cells now TRADE their real action at the starvation confidence scale gate.conf_scale = min(n/floor, 1) on the performance snapshot's gate digest)

    is_valid        BOOLEAN      NOT NULL DEFAULT false,  -- the per-cell GATE VERDICT (2026-10-16), PK member (2026-11-18): TRUE iff the cell's measured future returns cleared the side's dir_ave bar (buy >= 0.25% / sell >= 0%); the sample floor is NOT part of the verdict since 2026-10-19 (under-floor cells trade at the starvation sample scale min(n/floor, 1)); FALSE = observational (the ungated VRP twin, action wait) OR the REJECT tier's verdict (real action, engines/reject.py) — the negative-confidence row registers independently of the positive one
    is_in_portfolio BOOLEAN      NOT NULL DEFAULT false,  -- PK member (2026-10-23, user-directed): the PORTFOLIO-tier axis — an existing signal rule SOURCED by a portfolio is a SEPARATE row from the standalone one (the hedge source layer stamps REAL mov_rsi / rf_break rows at the market + leg codes under the SAME family vocabularies; the flag partitions the two tiers so each family run wipes and re-measures only its own). TRUE = the row was stamped by a portfolio family's SOURCE layer (every sourced cell, its id riding a portfolio_signal_rules.signal_rule_ids array or not) or is a pair-native member; FALSE = the standalone families' rows and the orchestrating composites (the group IS the composite). The cell's own test stays the unified dir_ave gate; the portfolio tier's combined audit lives in history_portfolio_signal_performance
    is_compounding  BOOLEAN      NOT NULL DEFAULT false,  -- PK member (2026-12-15, user-directed): the COMPOUNDING axis — TRUE = the CO-FIRE TWIN of a standalone trading cell (the SAME rule and key; its population = the plain cell's triggers on the (code, date) day-sides where at least one OTHER detection family fires the SAME side); FALSE = the plain cell (every trigger). The twin carries its OWN dated snapshots under the same flag (history_signal_performance) and NO history_signals rows — its events are the plain cell's on the co-fire days

    rule_entry      TEXT         NOT NULL,  -- the engine entry that runs the rule — the RuleEntry subclass name under analysis/analysis_signals/engines/signal_families/
    rule_params     JSONB        NOT NULL,  -- the CONSTANT rule definition the entry prepared for THIS cell (bar def, K, reentry flags, gate bars, confidence scale) — the MEASURED evidence (measure / pooled / gate verdict / confidence base / boost conf) lives in history_signal_performance as dated daily snapshots (2026-10-19)

    signal_rule_id  BIGINT       NOT NULL DEFAULT nextval('analysis_signals.signal_rule_id_seq'),  -- the rule row's SURROGATE ID — portfolio_signal_rules' one-to-one join key (see the header note: identifies the row EMISSION; the sequence carries the uniqueness a partitioned-table PK cannot)

    created_at      TIMESTAMP    NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_signal_rules PRIMARY KEY (code, sec_type, signal_type, signal_sub_type, trend, regime_state, action, is_in_portfolio, is_valid, is_compounding),
    CONSTRAINT chk_signal_rules_action CHECK (action BETWEEN 0 AND 2),  -- 2 = wait
    CONSTRAINT chk_signal_rules_trend CHECK (trend BETWEEN 0 AND 5),  -- 5 = unknown (the RSI re-entry classifier's unclaimed bucket, 2026-10-15)
    CONSTRAINT chk_signal_rules_regime CHECK (regime_state BETWEEN 0 AND 4),  -- 4 = all (POOLED)
    CONSTRAINT chk_signal_rules_sec_type CHECK (sec_type BETWEEN 0 AND 2)
) PARTITION BY HASH (code);

SELECT public.create_hash_partitions('analysis_signals', 'signal_rules', 16);

-- Family-first lookup (which cells exist for a family's universe).
CREATE INDEX IF NOT EXISTS idx_signal_rules_family
    ON analysis_signals.signal_rules (sec_type, signal_type);

-- Portfolio-roster join key (2026-12-08): portfolio_signal_rules'
-- signal_rule_ids BIGINT[] arrays join back to the rule rows through
-- signal_rule_id = ANY(ids) — the roster view's per-portfolio n_valid
-- count evaluated that lookup with NO supporting index, full-scanning
-- all 16 partitions once per portfolio row (monitor.sql_audit: 204s
-- avg per Hedge-Pairs page load). INCLUDE (is_valid) keeps the count
-- index-only.
CREATE INDEX IF NOT EXISTS idx_signal_rules_rule_id
    ON analysis_signals.signal_rules (signal_rule_id) INCLUDE (is_valid);

COMMENT ON TABLE analysis_signals.signal_rules IS 'Signal rules — the CONSTANT rule tier (replaces the retired signal_thresholds / signal_curves, 2026-10-14; measured items split out to history_signal_performance 2026-10-19). One row per (code, config, trend, regime, action) cell; history_signals is populated by REPLAYING these rules (the day''s own trend/regime select the cell). rule_entry names the RuleEntry engine subclass that runs the row; rule_params carry the CONSTANT rule definition (bar def, K, reentry flags, gate bars, confidence scale) — they differ per PK by design (trend asymmetry); the MEASURED evidence of each run lives in analysis_signals.history_signal_performance as dated daily snapshots. The family knowledge document lives ONE row per family in static.signal_rules_docs, seeded from database/sql/static/signal_rules/ — the rules API joins it per family at the read boundary.';
COMMENT ON COLUMN analysis_signals.signal_rules.is_valid IS 'The per-cell GATE VERDICT (2026-10-16), a PK member since 2026-11-18: TRUE iff the cell''s measured future returns (the sign-aligned dir_ave blend) cleared its side''s dir_ave bar — buy >= 0.25%, sell >= 0%. The sample floor is NOT part of the verdict since 2026-10-19: a cell under its floor trades at the starvation confidence scale (min(n / floor, 1), recomputed by readers from the latest snapshot''s n_episodes + this rule''s gate.sample_floor). FALSE comes in two independent kinds: observational (the ungated VRP twin, action wait — never trades, never fires live; negative-future-return evidence is DISCOURAGED and measured-out cells do not emit at all), and since 2026-11-16 the REJECT tier''s verdict (engines/reject.py, REAL action: the cell''s best candidate measured below the deep-negative bar) — that row carries the negative confidence independently (negative-bp history + live rows), which is why the flag joined the PK: the negative verdict never shares a positive row''s identity.';
COMMENT ON COLUMN analysis_signals.signal_rules.is_in_portfolio IS 'The PORTFOLIO-tier axis, a PK member since 2026-10-23 (user-directed): an existing signal rule SOURCED by a portfolio is a SEPARATE row from the standalone one — the hedge family''s source layer stamps REAL mov_rsi (signal_type 0) / rf_break (signal_type 6) rows at the market + leg-industry codes under the SAME family vocabularies, and the flag partitions the tiers so every family run wipes and re-measures only its own (a mov_rsi run never wipes the sourced rows; the hedge run never wipes the standalone ones). TRUE = the row was stamped by a portfolio family''s SOURCE layer (every sourced cell — its signal_rule_id rides a portfolio_signal_rules.signal_rule_ids array when the orchestration claimed it) or is a pair-native member; FALSE = the standalone families'' rows and the ORCHESTRATING composites (the group IS the composite). Membership as such lives in the ids arrays; the cell''s own test stays the unified dir_ave gate (is_valid); the combined audit over a portfolio''s member cells lives in analysis_signals.history_portfolio_signal_performance.pooled, and the gated member BENEFIT BOOST rides that table''s gate digest (applied by the live tier beside the starvation sample scale). Stamped by the pipeline in the same run that rewrites the portfolio groups (both churn together).';
COMMENT ON COLUMN analysis_signals.signal_rules.is_compounding IS 'The COMPOUNDING axis, a PK member since 2026-12-15 (user-directed; the co-fire study of the same day — same-side co-occurrence compounds, opposite-side co-fires cancel). TRUE = the CO-FIRE TWIN of a standalone trading cell: the SAME rule (same key, same rule_params bar / episode definition) whose population is the plain cell''s triggers on the (code, date) day-sides where at least one OTHER detection family fires the SAME side (positive standalone-tier events; the no-action marks and the reject rows are no fire). The twin exists only beside an is_valid TRUE, standalone-tier plain cell and carries is_valid = its OWN gate verdict on the co-fire population (the same dir_ave bar + the pooled tier, engines/evaluation.py). It has NO history_signals rows — its events are the plain cell''s on the co-fire day-sides — but its OWN dated snapshots live in analysis_signals.history_signal_performance under the same flag, written by the compounding pass (analysis/analysis_signals/compounding, python -m analysis.analysis_signals after the family loop; rule_params.compounding carries the definition and — version 2, the same day''s "RSI + MA Cross" direction — the PAIR RULES: compounding.pairs, one entry per partner family whose own same-side population with the cell clears the sample floor, the "<signal-1> + <signal-2>" grain of the cell''s compounding; a pair is evidence of its twin, never a second rule row). FALSE = the plain cell (every trigger of the rule). Readers of the TRADING set take the FALSE rows only: the live active set, the forecast''s active cells, the family wipes and the freshness probes exclude the twins — a twin is an EVIDENCE variant of its cell, never a second fire of the same trigger.';
COMMENT ON COLUMN analysis_signals.signal_rules.rule_entry IS 'The engine entry that runs the rule — the RuleEntry subclass name under analysis/analysis_signals/engines/signal_families/ (e.g. "MaCrossGdepthEntry", "RsiTailEntry"). The class implements the detection logic; this column is how a row finds its runner.';
COMMENT ON COLUMN analysis_signals.signal_rules.rule_params IS 'The CONSTANT rule definition (JSONB) the entry prepared for THIS cell: the breach bar def (per-code percentile / fixed sigma / gap pct per family semantics), the episode merge K, the reentry flags, the gate BAR constants (metric / min_pct / sample_floor / the observational ungated designation) and the confidence SCALE (depth_factor / depth_cap). Engine-generated, never hand-typed. The MEASURED half of the former payload — the evidence measure block (n_episodes / dir_ave / std / t / hit), the pooled evidence tier, the gate VERDICT, the confidence base (= the measured dir_ave) and the ohlcv boost conf — lives in analysis_signals.history_signal_performance as one dated snapshot per daily run (the 2026-10-19 split); the rules API re-merges the latest snapshot at the read boundary.';
COMMENT ON COLUMN analysis_signals.signal_rules.signal_rule_id IS 'The rule row''s SURROGATE ID (2026-10-18, signal_rule_id_seq) — the id analysis_signals.portfolio_signal_rules groups through its signal_rule_ids BIGINT[] arrays (a group''s rules: signal_rule_id = ANY(signal_rule_ids)). The rules tier is current-state (a family''s scope is wiped and re-inserted every run), so the id identifies a row EMISSION, not the cell across runs — the pipeline draws fresh ids per run and rewrites the portfolio groups in the same run. NOT a PK member: a hash-partitioned table can carry UNIQUE only over sets containing the partition key — the sequence carries the uniqueness.';
