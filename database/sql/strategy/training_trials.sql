
-- ----------------------------------------------------------------------------
--  Table: strategy.training_trials — one row per EVALUATED KERNEL.
--    The trainer optimizes the convolution kernels of a mixed signal-family
--    portfolio (2026-12-12, user-directed — the weight-matrix trainer is
--    REMOVED): one gate kernel at t, five history 1-D kernels at t-1..t-5,
--    the amplification factor (weights 0 / 0.5 / 1 / 2; the neutral kernel
--    — naive gate, history off — is the production default) and, since
--    2026-12-13, the three TODAY kernels (valuation / risk / position —
--    confidence scalers that read today only, inert at weight 0). A trial
--    is one kernel candidate the HIERARCHICAL STAGED coordinate sweep
--    evaluated on the training span (2026-12-12: Stage A gate → Stage B history →
--    Stage C amplify — the gate establishes signal quality, the history
--    must demonstrate additional value, the amplification is calibrated
--    next; 2026-12-13: Stage D today — the scalers sweep last, on the
--    frozen decision structure):
--      kernel          the KernelParams payload {gate, history, amplify,
--                      [valuation, risk, position]}
--      search_metrics  the training Calmar bundle (the sweep grade)
--      search_loss     the Calmar loss the sweep minimized
--      stage           WHICH stage evaluated the trial (label_dim domain
--                      training_stage: 0 baseline / 1 gate / 2 history /
--                      5 scaling; 3 amplify / 4 today = runs recorded
--                      before the two merged; NULL = a pre-staged
--                      flat-sweep row)
--    The test grade rides the RUN HEADER (only the winner is
--    graded on the test span — the train gate's comparator).
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: One training run's evaluated convolution kernels — each one's kernel payload with its training grade and the hierarchical search stage that evaluated it.
-- tags: training, 训练, trials, 试验, kernel, 卷积核, gate kernel, 门控核, kernel search, 核搜索, metrics, 指标, stage, 阶段

CREATE TABLE IF NOT EXISTS strategy.training_trials (
    run_id          BIGINT      NOT NULL REFERENCES strategy.training_runs(run_id)
                                ON DELETE CASCADE,
    trial_no        INTEGER     NOT NULL,
    kernel          JSONB       NOT NULL DEFAULT '{}'::jsonb,
    search_metrics  JSONB       NOT NULL DEFAULT '{}'::jsonb,
    search_loss     DOUBLE PRECISION NOT NULL,
    constraint_ok   BOOLEAN     NOT NULL DEFAULT FALSE,
    no_trades       BOOLEAN     NOT NULL DEFAULT FALSE,
    stage           SMALLINT    NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT pk_training_trials
        PRIMARY KEY (run_id, trial_no)
) PARTITION BY HASH (run_id);

-- Native hash partitions (8) keyed by run_id — created via the shared util
-- (database/sql/00_partition_utils.sql); children are named _p00.._p07
SELECT public.create_hash_partitions('strategy', 'training_trials', 8);

CREATE INDEX IF NOT EXISTS idx_training_trials_run
    ON strategy.training_trials (run_id, search_loss);

COMMENT ON TABLE  strategy.training_trials IS
    'Per-evaluated-kernel training log: one row per kernel candidate the hierarchical staged sweep evaluated — the kernel payload, its training Calmar grade and the search stage that evaluated it.';
COMMENT ON COLUMN strategy.training_trials.trial_no IS
    'The trial''s number (0 = the first baseline: the gate-only naive kernel — the production default).';
COMMENT ON COLUMN strategy.training_trials.kernel IS
    'The evaluated kernel payload {gate: {family: weight}, history: [{lag, weights}], amplify, [valuation / risk / position: {weight, …}]} — the gate at t, the history kernels at t-1..t-5, the amplification factor and (since 2026-12-13, only when one carries weight) the today kernels'' blocks: the valuation / risk / position confidence scalers that read today only.';
COMMENT ON COLUMN strategy.training_trials.search_metrics IS
    'The training (search) grade: Calmar bundle — loss, calmar, total_return, max_dd_pct, n_trades, per_code.';
COMMENT ON COLUMN strategy.training_trials.search_loss IS
    'The Calmar loss the coordinate sweep minimized (feasible → −Calmar; constraint-violating → 100 + 20·deficit − discount; no trades → 1000).';
COMMENT ON COLUMN strategy.training_trials.stage IS
    'WHICH stage of the hierarchical search evaluated the trial (static.label_dim domain training_stage): 0 baseline / 1 Stage A gate (family selection, history off) / 2 Stage B history (temporal structure, gate frozen) / 5 Stage C scaling (the amplification factor and the valuation / risk / position today kernels — the confidence scalers — set together by ONE exhaustive grid, everything earlier frozen; since 2026-12-14). 3 amplify / 4 today = the two separate scaler stages of runs recorded 2026-12-12..14, before they merged. NULL = a pre-staged row (the former flat sweep over all coordinates together).';
