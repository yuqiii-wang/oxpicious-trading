-- ============================================================================
--  Table: analysis_signals.history_signals
--
--  history_signals — one row per TRIGGER DAY (the event record,
--  populated by REPLAYING the signal_rules over history — the
--  redesigned tier, 2026-10-14): each qualifying episode's FIRST day,
--  with the day's indicator value, the cell's prepared bar it crossed
--  (denormalized per event) and the depth-scaled confidence. The owning
--  rule cell lives in 01_signal_rules.sql — (code, sec_type,
--  signal_type, signal_sub_type, trend, regime_state, action); the
--  event's action/regime restate the cell key the day fired under.
--
--  Populated by python -m analysis.analysis_signals (incremental at
--  (code, signal_type) granularity; --force deletes the sec_type's rows
--  and re-emits everything).
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The replayed history signal events — each rule cell's qualifying trigger days with the day's evidence and confidence; the macd family's 金叉/死叉 (macd_cross_up/dn) and ma_cross price-cross events replay here. COUNT events per day/family for 金叉/死叉家数 statistics instead of recomputing crosses from bars.
-- tags: history signals, 历史信号, trigger, 触发, signal events, 信号事件, macd, ma_cross, cross, 金叉, 死叉, 技术信号, crossover, signal counts, 家数, 次数, 统计, trigger dates, 触发日, signal review, 复盘, event list, 事件列表


DROP TABLE IF EXISTS analysis_signals.history_signals CASCADE;

CREATE TABLE analysis_signals.history_signals (
    code            TEXT          NOT NULL,  -- ticker (etf "510050" / index "000300" / stock)
    sec_type        SMALLINT      NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock
    signal_type     SMALLINT      NOT NULL,  -- label code (static.label_dim 'signal_type'): 0=mov_rsi 1=bollinger 2=ma_cross 5=momentum (3=options_wall / 4=options_vix — the options → underlying families re-instated 2026-12-15) — the strategy's detection family
    signal_sub_type SMALLINT      NOT NULL,  -- the strategy this event belongs to, as its static.label_dim ('signal_sub_type') THRESHOLD code (e.g. 'rsi14_2pct' / 'boll20_2p5std' / 'ma120_g5pct')
    date            DATE          NOT NULL,  -- the trigger day — each qualifying episode's FIRST day (the moment the signal becomes observable)
    time            TIME          NOT NULL,  -- the bar time of the recorded breach (history rows: 15:00:00 day close)

    action          SMALLINT      NOT NULL,  -- label code (static.label_dim 'action'): 0 buy (downward breach) | 1 sell (upward breach) | 2 wait (observational only since 2026-10-19 — the ungated VRP-declined twin; the sample-STARVED wait replay was retired: an under-floor cell's triggers now record its REAL action at the starvation-scaled confidence)
    signal          NUMERIC(16,6) NOT NULL,  -- the day's indicator value that crossed the bar (mov_rsi: the RSI value; bollinger: the σ-depth z; ma_cross: the price-vs-MA gap; options: the wall distance / corr value)
    signal_reference NUMERIC(14,6) NOT NULL, -- the bar crossed — the cell's prepared rule_params bar, denormalized per event
    confidence      INTEGER       NOT NULL DEFAULT 100,  -- the SCALED breach confidence in basis points (ROUND(10000 x base x scale(depth) x sample_scale) from the cell's rule_params — sample_scale = min(n/floor, 1) the starvation haircut, 1.0 for fully-sampled cells; NEGATIVE (2026-11-16) = the REJECT tier — the cell's measured evidence is AGAINST the action at this price (do NOT buy / do NOT sell), NEVER the inverse action)
    is_day_close_trigger BOOLEAN  NOT NULL DEFAULT TRUE,  -- TRUE = history row recorded at the day close (time 15:00:00)
    regime_state    SMALLINT      NOT NULL DEFAULT 0,  -- label code (static.label_dim 'regime'): the trigger day's market regime (0 calm / 1 hot / 2 panic / 3 quiet; 4 = the regime-free families' POOLED stamp)
    is_typical      BOOLEAN,  -- the trigger day's episode-PASS attribution where the family defines one (the uninterrupted-run / isolated-touch split); NULL = the family does not classify passes
    is_in_portfolio BOOLEAN  NOT NULL DEFAULT FALSE,  -- PK member (2026-10-23, user-directed): the event's rule cell belongs to the PORTFOLIO tier — sourced by a portfolio family's source layer (the hedge components' mov_rsi / rf_break rows riding the SAME family vocabularies at the market + leg codes) — mirroring signal_rules.is_in_portfolio so a sourced cell's events are SEPARATE rows from the standalone families' events at the same (code, sub, date, time); the portfolio_history_signals.cell_signals linkage keys carry it

    created_at      TIMESTAMP     NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_history_signals PRIMARY KEY (code, sec_type, signal_type, signal_sub_type, date, time, is_in_portfolio),
    CONSTRAINT chk_history_signals_action CHECK (action BETWEEN 0 AND 2),
    CONSTRAINT chk_history_signals_regime CHECK (regime_state BETWEEN 0 AND 4),
    CONSTRAINT chk_history_signals_sec_type CHECK (sec_type BETWEEN 0 AND 2)
) PARTITION BY HASH (code);

SELECT public.create_hash_partitions('analysis_signals', 'history_signals', 16);

-- Date-first lookup (UI / "signals on day X for sec_type Y").
CREATE INDEX IF NOT EXISTS idx_history_signals_date
    ON analysis_signals.history_signals (sec_type, signal_type, date);

-- Family-census covering index (the Singleton Strategy's SIGNAL TAGS
-- menu, database/sql_views/strategy/signal-families/signal_families.sql,
-- and any per-family census read): sec_type-first entries ordered
-- (signal_type, code, date) with the pickup filters (action,
-- confidence) in INCLUDE, so the whole-universe family census — the
-- menu has NO code/date candidate set by design — is an INDEX-ONLY
-- ordered scan: no heap pass over every partition, and the
-- GROUP BY signal_type + count(DISTINCT code) consumes the index order
-- directly (the former plan seq-scanned all 16 partitions then
-- external-sorted 1.4M rows to disk per call — 3.6s avg / 95s max,
-- monitor.sql_audit d1412d712410, 2026-12-18).
CREATE INDEX IF NOT EXISTS idx_history_signals_family_census
    ON analysis_signals.history_signals (sec_type, is_in_portfolio, signal_type, code, date)
    INCLUDE (action, confidence);

-- ----------------------------------------------------------------------------
--  Data-quality gates (shared helpers, see 00_partition_utils.sql): the
--  history confidence in integer basis points, in [-10000, 10000] — the
--  NEGATIVE half is the REJECT tier (2026-11-16, user-directed: a cell
--  whose best candidate measures a NEGATIVE sign-aligned dir_ave emits
--  its real action at negative confidence — REJECT the action at this
--  price, never the inverse action; the weak band [0, gate bar) stays
--  silent — unproven, not rejected).
-- ----------------------------------------------------------------------------
SELECT public.ensure_check_constraint(
    'analysis_signals.history_signals',
    'chk_history_signals_confidence',
    $chk$confidence BETWEEN -10000 AND 10000$chk$);

SELECT public.validate_pending_checks('analysis_signals');

COMMENT ON TABLE analysis_signals.history_signals IS 'History SIGNAL EVENTS: one row per qualifying trigger day, populated by REPLAYING analysis_signals.signal_rules over history — each qualifying episode''s FIRST day with the day''s indicator value, the crossed cell bar and the depth-scaled confidence. Populated by python -m analysis.analysis_signals; --force deletes the sec_type''s rows and re-emits.';
COMMENT ON COLUMN analysis_signals.history_signals.signal_reference IS 'The bar crossed — the firing rule cell''s prepared bar from signal_rules.rule_params, denormalized per event (per-code percentile / fixed sigma / gap pct per family semantics).';
COMMENT ON COLUMN analysis_signals.history_signals.confidence IS 'The SCALED breach confidence on the INTEGER basis-point scale: ROUND(10000 x base x scale(depth) x sample_scale) — the cell''s measured on-bar base amplified over the breach depth per its rule_params scale and multiplied by the starvation haircut min(n/floor, 1) (2026-10-19; 1.0 for fully-sampled cells); [-10000, 10000] since 2026-11-16 — a NEGATIVE value is the REJECT tier (engines/reject.py, a module fully separate from the positive-confidence path): the cell''s measured evidence is AGAINST the action at this price, so the row keeps the REAL action code with negative confidence = do NOT take it here (a negative SELL means "do not sell", never "buy").';
COMMENT ON COLUMN analysis_signals.history_signals.action IS 'The event''s action as its static.label_dim (''action'') domain SMALLINT code: 0 buy (downward breach — reversal up), 1 sell (upward breach — exit timing), 2 wait (observational; the only writer was the retired options_wall''s ungated VRP-declined breach twin, so no family writes new wait rows since its 2026-12-09 removal — the 2026-10-16 sample-STARVED wait replay was retired earlier: a cell under its sample floor records its REAL action at the starvation-scaled confidence (min(n/floor, 1) x the depth scale — the monotone guarantee kept as a REDUCED-CONFIDENCE trading record, never a not-trading-yet row).';
COMMENT ON COLUMN analysis_signals.history_signals.regime_state IS 'The trigger day''s market regime as its static.label_dim (''regime'') domain SMALLINT code (0 calm / 1 hot / 2 panic / 3 quiet; 4 = POOLED). Recorded context: mov_rsi/bollinger events fire under their own regime split cell; the regime-free families stamp 4 (the both-pooled options_wall / options_vix retired 2026-12-09).';
COMMENT ON COLUMN analysis_signals.history_signals.is_in_portfolio IS 'The event''s rule cell belongs to the PORTFOLIO tier (PK member since 2026-10-23, user-directed): TRUE = the event replays a cell SOURCED by a portfolio family''s source layer (the hedge components'' mov_rsi / rf_break rows riding the same family vocabularies at the market + leg-industry codes — the coordinated CELL signals the portfolio events'' cell_signals linkage fetches them through), FALSE = the standalone families'' events and the orchestrating composite events. Mirrors signal_rules.is_in_portfolio so a sourced cell''s episode-first records are SEPARATE rows from the standalone families'' events at the same (code, signal_sub_type, date, time) — the family runs and the --force purges partition on it exactly like the rules wipe scopes.';
