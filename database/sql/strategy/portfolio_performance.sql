-- ============================================================================
--  Portfolio Performance — strategy.portfolio_performance
--  One row per (mode, sec_type, code, strategy_name): the ACTIVE baseline
--  singleton run's performance, refreshed by strategy.portfolio on every
--  singleton run. This is the Portfolio tab's ordered-list substrate — the
--  ranking blend (1/2 PnL + 1/2 negative risk score) is computed at READ
--  time over the filtered peer group (sql_views strategy/portfolio), so
--  this table stores only the RAW measures.
--
--  Sources per row:
--    strategy_identity    — the run header (is_active, parent_seq_id IS NULL,
--                           status 'completed' rows only)
--    strategy_daily       — the LAST row's total_pnl (realized + unrealized
--                           MTM) and its trade_date as as_of
--    strategy_results     — total_buy_cost (peak capital) for return_pct
--    strategy_risks       — risk_score + risk_grade
--
--  mode (domain 'portfolio_mode'): 0 singleton today; 1 pairs / 2 multi
--  reserved — NO FK on seq_id because a future mode's runs may live in a
--  different run registry; stale-row cleanup is the sync's job instead.
--
--  Small table (one row per active run ≈ a few thousand) — NOT
--  hash-partitioned.
-- ============================================================================

-- ----------------------------------------------------------------------------
--  Schema + grants (mirrors algo_configs.sql; idempotent so this file can
--  run standalone).
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each security's active singleton run outcome for the Portfolio list — total PnL with the open-position mark, return against peak capital, and the official risk score, refreshed on every singleton run.
-- tags: portfolio performance, 组合绩效, pnl, 盈亏, risk score, 风险分, ranking, 排名, singleton, 单一策略, reference, 参考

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
--  Table: strategy.portfolio_performance
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS strategy.portfolio_performance (
    mode            SMALLINT      NOT NULL DEFAULT 0,
    sec_type        TEXT          NOT NULL DEFAULT 'index'
        CHECK (sec_type IN ('index', 'etf', 'stock', 'debt')),
    code            TEXT          NOT NULL,
    strategy_name   TEXT          NOT NULL,
    seq_id          BIGINT        NOT NULL,

    -- Performance measures (raw; the blend lives in the read views)
    total_pnl       NUMERIC(24,4),   -- last strategy_daily.total_pnl (realized + unrealized MTM)
    return_pct      NUMERIC(14,6),   -- total_pnl / total_buy_cost * 100 (NULL when no BUY)
    risk_score      NUMERIC(24,4),   -- strategy_risks.risk_score (higher = more dangerous)
    risk_grade      TEXT,            -- LITTLE / LOW / MODERATE / ELEVATED / HIGH

    n_trades        INTEGER,         -- n_buys + n_sells (strategy_results)
    run_start_date  DATE,            -- strategy_results.start_date
    run_end_date    DATE,            -- strategy_results.end_date (NULL = open)
    as_of           DATE,            -- the last strategy_daily trade_date
    updated_at      TIMESTAMPTZ    NOT NULL DEFAULT now(),

    CONSTRAINT pk_portfolio_performance
        PRIMARY KEY (mode, sec_type, code, strategy_name)
);

-- Stale-row cleanup: the sync deletes rows whose seq_id no longer belongs
-- to an active baseline run of that mode (per-mode sweep).
CREATE INDEX IF NOT EXISTS idx_portfolio_performance_seq
    ON strategy.portfolio_performance (mode, seq_id);

COMMENT ON TABLE  strategy.portfolio_performance IS
    'Per (mode, sec_type, code, strategy_name) ACTIVE singleton-run performance: total PnL (realized + unrealized), return vs peak capital, official risk score. The Portfolio list''s substrate; refreshed by strategy.portfolio on every singleton run.';
COMMENT ON COLUMN strategy.portfolio_performance.mode IS
    'Portfolio mode (static.label_dim ''portfolio_mode''): 0 singleton today; 1 pairs / 2 multi reserved.';
COMMENT ON COLUMN strategy.portfolio_performance.sec_type IS
    'Security universe: index / etf / stock / debt (mirrors strategy_identity.sec_type).';
COMMENT ON COLUMN strategy.portfolio_performance.code IS
    'Security code (index/etf bare, stock suffixed, debt curve_<tenor>).';
COMMENT ON COLUMN strategy.portfolio_performance.strategy_name IS
    'The run''s strategy_name (e.g. macd, oracle_ft10, portfolio:macd+ma_cross_ft10) — the singleton family whose active run this row mirrors.';
COMMENT ON COLUMN strategy.portfolio_performance.seq_id IS
    'The mirrored strategy_identity.seq_id (active baseline run). No FK: a future pairs/multi mode''s runs may live in another registry — stale rows are the sync''s cleanup job.';
COMMENT ON COLUMN strategy.portfolio_performance.total_pnl IS
    'The run''s LAST strategy_daily row total_pnl = realized_pnl_cum + unrealized_pnl (open-position mark included). NULL when the run has no daily row.';
COMMENT ON COLUMN strategy.portfolio_performance.return_pct IS
    'total_pnl / strategy_results.total_buy_cost * 100 — the scale-free measure (NULL when the run made no BUY).';
COMMENT ON COLUMN strategy.portfolio_performance.risk_score IS
    'strategy_risks.risk_score — the exponential rolling-window score, HIGHER = MORE DANGEROUS (the list''s negative leg).';
COMMENT ON COLUMN strategy.portfolio_performance.risk_grade IS
    'strategy_risks.risk_grade: LITTLE / LOW / MODERATE / ELEVATED / HIGH (display only).';
COMMENT ON COLUMN strategy.portfolio_performance.n_trades IS
    'n_buys + n_sells from strategy_results.';
COMMENT ON COLUMN strategy.portfolio_performance.run_start_date IS
    'strategy_results.start_date (first decision exec_date).';
COMMENT ON COLUMN strategy.portfolio_performance.run_end_date IS
    'strategy_results.end_date (last decision exec_date; NULL = open-ended).';
COMMENT ON COLUMN strategy.portfolio_performance.as_of IS
    'The last strategy_daily trade_date — how fresh this performance snapshot is.';
