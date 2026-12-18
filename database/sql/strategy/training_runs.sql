-- ============================================================================
--  Training Process — the kernel trainer's run history + trial log.
--
--  Persists what `python -m strategy.factors_and_algos._kernel.train`
--  (the UI "Train Model" button) does:
--
--    strategy.training_runs    one row per training run (header + outcome).
--                              status 'running' is inserted at start and
--                              flipped to 'completed' / 'failed' at exit,
--                              so crashed runs stay visible.
--    strategy.training_trials  one row per EVALUATED KERNEL (trial_no =
--                              the trial's number): the kernel, its
--                              training (search) Calmar grade. The
--                              test grade rides the run header
--                              (only the winner is graded on the test
--                              span).
--
--  The trainer optimizes the CONVOLUTION KERNELS of a mixed signal-family
--  portfolio (2026-12-12, user-directed — the weight-matrix / Optuna /
--  Omega / Kelly trainer is REMOVED): one gate kernel over the families
--  at t, five history 1-D kernels at t-1..t-5, the amplification factor
--  (kernel weights 0 / 0.5 / 1 / 2; the neutral kernel — naive gate,
--  history off — is the production default), searched by the
--  HIERARCHICAL staged coordinate sweep (Stage A gate → Stage B history
--  → Stage C amplify) and shipped only on a strict test win over the
--  gate-only baseline. Since 2026-12-13 three TODAY KERNELS (valuation
--  / risk / position — confidence scalers that read today only, inert
--  at weight 0) sweep last as Stage D on the frozen decision structure.
--
--  Also augments strategy.algo_configs with IS_DEFAULT so the UI can show
--  the algo's DEFAULT_PARAMS row alongside the trained rows:
--    is_default = TRUE  — the reserved wide-range row [1900-01-01,
--                         9999-12-31] written by ensure_default_config;
--                         training NEVER overwrites it.
--    is_default = FALSE — a trained row [train_date, 9999-12-31] written
--                         by the trainer; the loader (ORDER BY
--                         start_date DESC) picks the latest one, keeping
--                         user-authored dated rows in precedence.
--
--  Usage: psql -d strategy -f strategy/00_init.sql (master list; the
--  training tables live in training_runs.sql + training_trials.sql)
-- ============================================================================

-- ----------------------------------------------------------------------------
--  Schema + grants (mirrors 04_factors_and_algos.sql; idempotent).
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: One strategy-training process — the log header of a convolution-kernel search for one security and strategy.
-- tags: training, 训练, kernel, 卷积核, gate kernel, 门控核, kernel search, 核搜索, process log, 过程日志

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
--  Table: strategy.training_runs — one row per Train Model invocation.
--
--  NOT hash-partitioned: process-log registry keyed by a surrogate IDENTITY
--  (run_id). Partitioning by the identity column itself would only scatter an
--  append-only log; lookups go through idx_training_runs_key
--  (sec_type, sec_code, strategy_name, started_at DESC). The per-trial FACT
--  table training_trials below IS hash-partitioned by run_id.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS strategy.training_runs (
    run_id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sec_type        TEXT          NOT NULL DEFAULT 'index'
        CHECK (sec_type IN ('index', 'etf', 'stock', 'debt')),
    sec_code        TEXT          NOT NULL,
    strategy_name   TEXT          NOT NULL,
    -- Study inputs (CLI args snapshot)
    trials          INTEGER       NOT NULL,
    seed            INTEGER,
    test_frac       REAL          NOT NULL DEFAULT 0.2,
    statics         JSONB         NOT NULL DEFAULT '{}'::jsonb,
    gpu_mode        TEXT          NOT NULL DEFAULT 'auto',
    -- Lifecycle
    status          TEXT          NOT NULL DEFAULT 'running'
        CHECK (status IN ('running', 'completed', 'failed')),
    started_at      TIMESTAMPTZ   NOT NULL DEFAULT now(),
    finished_at     TIMESTAMPTZ,
    error_text      TEXT,
    -- Outcome (the winner)
    winner_trial_no INTEGER,
    space_size      NUMERIC,      -- combinatorics (7^~83 for a 14-family free arrangement) — int4 overflows; exact unbounded
    best_params     JSONB,   -- the winner's kernel cell ∪ the fixed keys (what gets upserted)
    winner_kernel   JSONB,   -- the winning kernel payload {gate, history, amplify, valuation, risk, position}
    search_metrics  JSONB,   -- the winner's training (search) Calmar bundle
    test_metrics    JSONB,   -- the winner's test Calmar bundle (+ risk score)
    report          JSONB,   -- {full_series, gate (+ gate.uncertainty), stages, diagnostics} report bundle
    log_text        TEXT     -- captured human-readable training log lines
);

CREATE INDEX IF NOT EXISTS idx_training_runs_key
    ON strategy.training_runs (sec_type, sec_code, strategy_name, started_at DESC);

COMMENT ON TABLE  strategy.training_runs IS
    'One row per "Train Model" run (the kernel trainer: baselines → coordinate sweeps → test grade → train gate). Written by training_store.py.';
COMMENT ON COLUMN strategy.training_runs.trials IS
    'The evaluation budget (max_evals) — how many kernel candidates the run may backtest (the trial rows'' count).';
COMMENT ON COLUMN strategy.training_runs.space_size IS
    'Size of the categorical kernel space the arrangement spans (formal — the sweep visits a fraction of it). NUMERIC: the free arrangement is 7^(families + 5·accumulated + 1 + today) — ~1.5e70 for a 14-family study, far past int8; the UI renders it grouped.';
COMMENT ON COLUMN strategy.training_runs.best_params IS
    'The winning kernels'' param cell plus the fixed keys they were graded at (conf_threshold, min_holding_period, params_version) — what a gate pass upserts into algo_configs.';
COMMENT ON COLUMN strategy.training_runs.winner_kernel IS
    'The winning kernel payload in its FULL shape {gate: {family: weight}, history: [{lag, weights}], amplify, valuation / risk / position: {weight, …}} — the gate kernel at t, the five history 1-D kernels at t-1..t-5, the amplification factor and the three today kernels (confidence scalers reading today only since 2026-12-13; the ledger shows every block, inert or not — best_params carries only the ones with weight).';
COMMENT ON COLUMN strategy.training_runs.search_metrics IS
    'The winner''s training (search) grade: Calmar of the coordinate-sweep span, max DD, trades.';
COMMENT ON COLUMN strategy.training_runs.test_metrics IS
    'The winner''s test grade: Calmar (return ÷ max drawdown), max DD, total return, official risk score.';
COMMENT ON COLUMN strategy.training_runs.report IS
    'Run report bundle: {full_series: {winner, baseline}, stages: {gate, history, scaling: {stage, title, seed, n_coordinates, n_evals, n_committed, grid: {amplify_levels, today_kernels, today_points, blocks}, today: {n_points, n_live, inert: {trial_no, loss, calmar}, best: {trial_no, weights, loss, calmar} | skipped}, winner_trial_no, search_loss, kernel}} (the hierarchical stages'' blocks — scaling = Stage C since 2026-12-14, the amplification + today-kernel exhaustive grid; `today` inside it is the today-kernel verdict the Model Configs dialog shows. amplify / today = the two blocks of runs recorded 2026-12-12..14, before the scalers merged), gate: {passed, winner, baseline (the gate-only naive kernel on the untouched test span), uncertainty: {reps, block, level, seed, days, stationary/moving_block: {delta_cum_return/delta_annualized/delta_drawdown/delta_calmar: {point, ci_low, ci_high, p_better, valid_frac}}, sensitivity, seconds, skipped_reason?}}, diagnostics: {pbo: {value, n_trials, n_combos, s_blocks | skipped}, dsr: {dsr, sr_winner_daily/annualized, sr_benchmark_daily, n_trials, skew, kurtosis, days | skipped}, bonferroni?: {p_raw, p_adj, n_trials}, note}} — the uncertainty block is the train gate''s block-bootstrap CI layer (candidate-vs-baseline differential; the gate ships only when the stationary Δ annualized return''s 95% CI lower bound is above 0), pbo/dsr are report-only diagnostics over the sweep''s trial family (2026-12-12).';
COMMENT ON COLUMN strategy.training_runs.status IS
    'running → completed | failed (a crashed run stays running/failed so it is visible in the UI).';
COMMENT ON COLUMN strategy.training_runs.log_text IS
    'The captured log lines of the run (method banner, per-evaluation lines, grade + gate lines).';
