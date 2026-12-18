-- ============================================================================
--  Forecast Next Day — the ±kσ next-day SCENARIO DECISION register.
--  Written by the singleton strategy's own forecast pass (the tail hook
--  of every strategy.singleton_trading run of the nightly portfolio —
--  strategy_daily steps 1 / 4 / 7 — or the Strategy → Forecast page's
--  Run Forecast button): per (anchor bar date, code), the trailing-20d
--  population σ of daily returns projects six next-day closes (±1σ/±2σ/
--  ±3σ) and each scenario records WHAT THE SINGLETON STRATEGY WOULD
--  DECIDE under that close — the strategy's own signal path (the
--  picked-up family events of the synthetic day → the kernel blend with
--  the code's resolved gate / history / continuous kernels → the
--  engine's execution gate), with the constituent factors that fed the
--  gate and the model config the decision was made under.
--
--  Row grain: trigger_no 0 is the scenario DECISION row — the strategy's
--  consolidated action (NULL = no action), its confidence, the kernel
--  state / scores, the execution reading, the ``__MIX__`` evidence and
--  the model-config snapshot; trigger_no 1..n carries ONE constituent
--  family event each (the picked-up event that fed the gate that day,
--  with its projected breach evidence and its gate share). Scenario
--  constants (base_close, σ, forecast_close, change_pct) are
--  denormalized onto every row of the scenario so per-signal reads are
--  self-contained.
--
--  PK: (anchor_date, sec_type, code, direction, sigma_mult, trigger_no)
--
--  Rows written before 2026-12-14 (the retired rule-cell projection:
--  a trigger_no 0 marker with NULL action, per-cell fired rows) carry
--  no model_config and none of the decision columns — the API flags
--  them as legacy.
--
--  Usage: psql -d analytics -f strategy/00_init.sql (master list)
-- ============================================================================

-- ----------------------------------------------------------------------------
--  Schema + grants (mirrors algo_configs.sql; idempotent so this file can
--  run standalone).
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Next-day ±kσ scenario decision register — projected closes from the 20d return σ and what the singleton strategy would decide under each scenario (its kernel-blended action, the constituent factors and the model config).
-- tags: forecast, 预测, sigma scenarios, 波动率情景, strategy decision, 策略决策, signal trigger, 信号触发, model config, 模型配置, kernel, 卷积核, reference, 参考

CREATE SCHEMA IF NOT EXISTS strategy;

GRANT USAGE ON SCHEMA strategy TO public;
GRANT USAGE ON SCHEMA strategy TO anon;
GRANT USAGE ON SCHEMA strategy TO authenticated;
GRANT USAGE ON SCHEMA strategy TO service_role;

ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT ALL ON TABLES TO public;
ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT ALL ON SEQUENCES TO public;

ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT SELECT ON TABLES TO anon;
ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT ALL ON TABLES TO service_role;

ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT USAGE, SELECT ON SEQUENCES TO anon;
ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT USAGE, SELECT ON SEQUENCES TO authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT ALL ON SEQUENCES TO service_role;

GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA strategy TO postgres;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA strategy TO postgres;

-- ----------------------------------------------------------------------------
--  Table: strategy.forecast_next_day
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS strategy.forecast_next_day (
    anchor_date         DATE          NOT NULL,
    sec_type            SMALLINT      NOT NULL,
    code                TEXT          NOT NULL,
    direction           SMALLINT      NOT NULL,
    sigma_mult          SMALLINT      NOT NULL,
    trigger_no          SMALLINT      NOT NULL,
    base_close          NUMERIC(18,4) NOT NULL,
    sigma_20d_pct       NUMERIC(12,8) NOT NULL,
    forecast_close      NUMERIC(18,4) NOT NULL,
    forecast_change_pct NUMERIC(12,8) NOT NULL,
    -- the strategy's DECISION (trigger_no 0): the consolidated action of
    -- the singleton strategy's kernel blend under the scenario
    action              SMALLINT,
    confidence          NUMERIC(10,4),
    kernel_state        SMALLINT,
    gate_score          NUMERIC(10,4),
    hist_score          NUMERIC(10,4),
    kernel_scale        NUMERIC(10,4),
    position_open       BOOLEAN,
    would_execute       BOOLEAN,
    signal_reason       TEXT,
    model_config        JSONB,
    -- one CONSTITUENT family event of the scenario day (trigger_no > 0):
    -- the picked-up event that fed the gate, with its breach evidence
    signal_type         SMALLINT,
    signal_sub_type     SMALLINT,
    signal_value        NUMERIC(18,6),
    signal_threshold    NUMERIC(18,6),
    signal_excess_pct   NUMERIC(12,6),
    confidence_bp       INTEGER,
    gate_weight         NUMERIC(8,4),
    contribution        NUMERIC(10,4),
    -- the day context of the scenario (both row kinds)
    trend_state         SMALLINT,
    regime_state        SMALLINT,
    strategy_name       TEXT          NOT NULL,
    created_at          TIMESTAMPTZ   NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ   NOT NULL DEFAULT now(),

    CONSTRAINT pk_forecast_next_day
        PRIMARY KEY (anchor_date, sec_type, code, direction, sigma_mult, trigger_no),
    CONSTRAINT chk_forecast_next_day_sigma_mult
        CHECK (sigma_mult BETWEEN 1 AND 3),
    CONSTRAINT chk_forecast_next_day_trigger_no
        CHECK (trigger_no >= 0),
    -- the DECISION row (trigger_no = 0) is the strategy's consolidated
    -- verdict — never a family event; a constituent row (trigger_no > 0)
    -- must carry its event identity.
    CONSTRAINT chk_forecast_next_day_trigger_shape CHECK (
        (trigger_no = 0 AND signal_type IS NULL AND signal_sub_type IS NULL)
        OR (trigger_no > 0 AND signal_type IS NOT NULL
            AND signal_sub_type IS NOT NULL AND action IS NOT NULL)
    )
) PARTITION BY HASH (code);

-- Native hash partitions (8) keyed by code — created via the shared util
-- (database/sql/00_partition_utils.sql); children are named _p00.._p07
SELECT public.create_hash_partitions('strategy', 'forecast_next_day', 8);

-- Latest-anchor reads per code (the Forecast page's default view).
CREATE INDEX IF NOT EXISTS idx_forecast_next_day_code_anchor
    ON strategy.forecast_next_day (code, anchor_date DESC);

COMMENT ON TABLE  strategy.forecast_next_day IS
    'Next-day ±kσ scenario decision register: projected closes from the 20d return σ + what the singleton strategy would decide under each scenario — its kernel-blended action, the constituent factors and the model config (written by the strategy.singleton_trading forecast hook / strategy.forecast_next_day).';
COMMENT ON COLUMN strategy.forecast_next_day.anchor_date IS
    'The REAL bar date the forecast is anchored on (the code''s latest bar the strategy run can decide on).';
COMMENT ON COLUMN strategy.forecast_next_day.sec_type IS
    'static.label_dim domain sec_type (0 etf, 1 index, 2 stock, 3 industry, 4 debt).';
COMMENT ON COLUMN strategy.forecast_next_day.code IS
    'Security code (e.g. index code 000001).';
COMMENT ON COLUMN strategy.forecast_next_day.direction IS
    'static.label_dim domain forecast_direction (0 down, 1 up) — the scenario''s side of the σ move.';
COMMENT ON COLUMN strategy.forecast_next_day.sigma_mult IS
    'The σ multiplier k ∈ {1, 2, 3} of the projected next-day move.';
COMMENT ON COLUMN strategy.forecast_next_day.trigger_no IS
    '0 = the scenario DECISION row (the singleton strategy''s consolidated verdict under the scenario); 1..n = one constituent family event per row (a picked-up event that fed the gate that day).';
COMMENT ON COLUMN strategy.forecast_next_day.base_close IS
    'The anchor date''s official close.';
COMMENT ON COLUMN strategy.forecast_next_day.sigma_20d_pct IS
    'Population std (ddof=0, the bollinger convention) of the trailing 20 close-to-close pct returns at the anchor, in PERCENT.';
COMMENT ON COLUMN strategy.forecast_next_day.forecast_close IS
    'The synthetic next-day close = base_close × (1 ± k·σ) (σ in return units).';
COMMENT ON COLUMN strategy.forecast_next_day.forecast_change_pct IS
    'forecast_close / base_close − 1, in PERCENT (±k·sigma_20d_pct by construction).';
COMMENT ON COLUMN strategy.forecast_next_day.action IS
    'static.label_dim domain action (0 buy, 1 sell). trigger_no 0: the singleton strategy''s consolidated decision under the scenario (NULL = no action — the gate stayed under the dust threshold or the families netted out); trigger_no > 0: the constituent event''s own action.';
COMMENT ON COLUMN strategy.forecast_next_day.confidence IS
    'trigger_no 0: the strategy''s consolidated |signal_confidence| after the kernel blend and the dust filter (0 = no action; the BUY size / SELL fraction the engine would trade); trigger_no > 0: the event''s NORMALIZED replay magnitude (the own-history rank mapped onto the band, 75..100 — the kernel''s input stage). NULL on legacy rows.';
COMMENT ON COLUMN strategy.forecast_next_day.kernel_state IS
    'static.label_dim domain kernel_state (0 inactive, 1 gate, 2 amplify, 3 nullify) — the kernel blend''s decision state at the synthetic bar: the gate did not fire / fired alone / was amplified by an agreeing day-potential history / nullified a disagreeing one. trigger_no 0 only.';
COMMENT ON COLUMN strategy.forecast_next_day.gate_score IS
    'The gate kernel''s raw score at the synthetic bar — the families'' gate-weighted average signal (the ONLY action source: it fires at |gate_score| >= the conf threshold). trigger_no 0 only.';
COMMENT ON COLUMN strategy.forecast_next_day.hist_score IS
    'The history kernel''s raw day-potential score at the synthetic bar (t-1..t-5 buy / sell potentials; it only scales a fired gate). trigger_no 0 only.';
COMMENT ON COLUMN strategy.forecast_next_day.kernel_scale IS
    'The factor the continuous kernels (valuation / risk / position) applied to the fired decision (|conf| / |base|); NULL when no continuous dim is live or the gate did not fire. trigger_no 0 only.';
COMMENT ON COLUMN strategy.forecast_next_day.position_open IS
    'trigger_no 0: TRUE when the engine''s book ENTERING the synthetic day holds a position (after the anchor bar''s own pending decision) — the SELL gate''s precondition. NULL on constituent rows.';
COMMENT ON COLUMN strategy.forecast_next_day.would_execute IS
    'trigger_no 0: the engine''s execution reading — a BUY always fills (long-only entry); a SELL only into a position held min_holding_period bars past the last BUY. NULL on constituent rows.';
COMMENT ON COLUMN strategy.forecast_next_day.signal_reason IS
    'The strategy''s own __MIX__ evidence of the synthetic bar — the same text the trade_decision rows carry: each family''s gate share and signal, the kernel state / scores / day potentials / continuous tilts. trigger_no 0 only.';
COMMENT ON COLUMN strategy.forecast_next_day.model_config IS
    'The model config the decision was made under (trigger_no 0): the decision logic version, the resolved kernel (gate weights, history day rows, amplify, continuous dims, normalization), the conf / holding gates, the params version, the config provenance, the gate''s families with their shares + scenario-evaluability (per code), and inputs_through — the inputs horizon: the last bar whose family events + trend the analysis_signals step had recorded for the code when the decision was made (behind the anchor_date = a provisional decision made while that step lagged the bar; re-registered by the next pass once it catches up). NULL on rows of the retired rule-cell logic (before 2026-12-14).';
COMMENT ON COLUMN strategy.forecast_next_day.signal_type IS
    'static.label_dim domain signal_type — the constituent event''s family (NULL on the decision row).';
COMMENT ON COLUMN strategy.forecast_next_day.signal_sub_type IS
    'static.label_dim domain signal_sub_type — the constituent event''s sub type.';
COMMENT ON COLUMN strategy.forecast_next_day.signal_value IS
    'The scenario value in the constituent event''s bar space (e.g. the synthetic-day RSI, boll z, logret).';
COMMENT ON COLUMN strategy.forecast_next_day.signal_threshold IS
    'The event''s resolved bar (from its rule_params.bar_def) under this scenario — as of the synthetic day.';
COMMENT ON COLUMN strategy.forecast_next_day.signal_excess_pct IS
    '(signal_value − signal_threshold) / |signal_threshold| × 100.';
COMMENT ON COLUMN strategy.forecast_next_day.confidence_bp IS
    'The PROJECTED breach confidence in basis points — the live tier''s rules_confidence_bp formula (base_pct × depth scale × sample scale) evaluated at the synthetic value.';
COMMENT ON COLUMN strategy.forecast_next_day.gate_weight IS
    'The constituent family''s gate share at the synthetic bar (its gate weight over the gate''s weight total).';
COMMENT ON COLUMN strategy.forecast_next_day.contribution IS
    'gate_weight × the event''s signed normalized magnitude — what the constituent added to the gate score.';
COMMENT ON COLUMN strategy.forecast_next_day.trend_state IS
    'static.label_dim domain trend — the day-context trend of the scenario (the latest known at the anchor; tomorrow assumed = today, a documented approximation).';
COMMENT ON COLUMN strategy.forecast_next_day.regime_state IS
    'static.label_dim domain regime — the day-context regime of the scenario (same latest-known approximation).';
COMMENT ON COLUMN strategy.forecast_next_day.strategy_name IS
    'The singleton strategy the decision applies to (the nightly mixed portfolio).';
