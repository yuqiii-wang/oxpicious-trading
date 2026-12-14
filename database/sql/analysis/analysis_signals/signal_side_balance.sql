-- ============================================================================
--  Signal rules audit — the SIDE-BALANCE LADDER (the buy/sell bias audit)
--  Table: analysis_signals.signal_side_balance — one row per side per
--  BAR STEP of a swept signal SERIES: what the BUY or the SELL side's
--  population and measured edge read if the side's bar param sat at
--  that step. Built by `python -m analysis.signal_rules_audit --balance`
--  (the SideBalanceStep), read by the Signal Rules Audit page's side-
--  balance panel (/api/analysis/signals-audit/balance).
--
--  WHY: the standalone families' two sides are NOT mirror images. The
--  audit measures, per series, where the buy/sell count imbalance comes
--  from and what it costs to remove it:
--    - the RAW episode ratio at the SAME bar (the distribution's own
--      asymmetry — bear moves are sharper, so extreme LOW readings
--      outnumber extreme HIGH ones);
--    - the EVIDENCE GATE's pass rate per side (cells whose measured
--      forward return clears the side's bar: buy >= 0.25%, sell >= 0%);
--    - the post-gate fires (what ships) and the bar step at which the
--      thin side's fires would MATCH the other side's shipped total
--      (the EVEN row) — plus the edge paid to get there.
--
--  GRAIN: a SERIES is one family's (window | axis) — e.g. rsi14, mom5,
--  hv20 — identified by its ANCHOR sub type `series_sub_type` (the
--  series' DEEPEST shipped step's registered signal_sub_type code; the
--  extended steps are audit-only vocabulary and carry no code of their
--  own). Every row is keyed (series, action, bar_step): the step's
--  param value — the tail PERCENT for the per-code adaptive quantile
--  families (mov_rsi / momentum / volatility / mfi) or the band k in
--  SIGMA for the fixed band family (bollinger). The families NEST
--  (a deep breach counts once, at its deepest claim), so a step's own
--  columns describe its BAND and the *_at_bar columns the whole side
--  with its bar sitting at that step (every step at least as deep).
--
--  MEASUREMENT (the production contract, re-run by the audit): the
--  engines build the candidates on a WIDENED grid; every candidate's
--  episode-first days are measured per (code, trend[, regime]) cell
--  with the pipeline's own EpisodeDetector / cell_stats / CellGate /
--  pooled tier over the fixed forward blend (0/3/5/10/20d).
--    n_cells / n_cells_pass / n_episodes / n_fires   the step's band:
--        cells carrying a trigger, cells clearing the side's gate, raw
--        episode-first triggers, triggers in the passing cells (the
--        BUY pooled tier applied — a demoted side fires nothing)
--    edge_bp / hit_rate / t_stat        GATED — the passing cells'
--        measurable triggers, in sample (what the tier would ship; the
--        selection is made on the same data, so it flatters both sides)
--    n_ungated / edge_ungated_bp / hit_ungated      EVERY cell — the
--        step's raw quality
--    n_wf / edge_wf_bp / hit_wf        WALK-FORWARD — the cells selected
--        on the first half (trigger year <= WALK_FORWARD_SPLIT_YEAR)
--        at the production gate, evaluated on the second half (the
--        honest out-of-sample edge of the gated population)
--    *_at_bar          the cumulative view: n_fires_at_bar plus the
--        gated / ungated / walk-forward edges of every step at least
--        as deep, n-weighted
--    excess_wf_at_bar_bp   the walk-forward edge beyond the same-period
--        unconditional drift (the frame's mean forward blend): buy =
--        edge - drift, sell = edge + drift — positive means the signal
--        beat simply holding through it
--  Edge = the SIGN-ALIGNED favorable forward blend in basis points
--  (buy: +blend; sell: -blend), so a NEGATIVE sell edge reads "the
--  price kept rising after the signal".
--
--  THE EVEN ROW (is_even): the thin side's interpolated bar step at
--  which n_fires_at_bar reaches the other side's shipped total (linear
--  inside the bracketing band); its band columns carry the slice of
--  the bracketing band up to that step and `stance` the stylized
--  LONG/FLAT comparison — long from a buy fire to the next sell fire,
--  per code, at the shipped bars vs at the bracketing LOOSER step
--  (exposure, Sharpe, total return, the average hold) beside buy &
--  hold. A series whose thin side cannot reach the other side's total
--  inside the swept grid carries no even row.
--
--  CURRENT-STATE: the whole ladder of a scope is deleted and rewritten
--  by each --balance run (as_of = the family frame's data horizon).
--  Not year-partitioned — the gate verdict is a whole-history cell
--  test; the walk-forward split is the time dimension.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The buy/sell bias ladder of each signal series — how many buy and sell signals fire at each bar step, the gate's pass rate per side, their in-sample and walk-forward edges, and the bar at which the thin side would match the other — the audit of whether the two sides should be evened and what it costs.
-- tags: signal rules audit, 信号规则审计, side balance, 买卖平衡, buy sell bias, 买卖偏差, buy/sell asymmetry, 买卖不对称, side bias, 方向偏差, bar ladder, 阈值阶梯, loose bar, 放松阈值, even bar, 均衡阈值, walk-forward, 样本外, gate pass rate, 门控通过率, signal family, 信号家族, exit timing, 卖出时机, audit, 审计


CREATE TABLE IF NOT EXISTS analysis_signals.signal_side_balance (
    sec_type            SMALLINT      NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock
    signal_type         SMALLINT      NOT NULL,  -- label code (static.label_dim 'signal_type'): the family (0=mov_rsi 1=bollinger 5=momentum 12=volatility 16=mfi)
    series_sub_type     SMALLINT      NOT NULL,  -- label code (static.label_dim 'signal_sub_type'): the SERIES anchor — the registered sub type of the series' deepest shipped step (rsi14_1pct / mom5_1pct / hv20_5pct / mfi14_1pct / boll20_3std); the extended steps are audit-only and hang under it
    action              SMALLINT      NOT NULL,  -- label code (static.label_dim 'action'): 0 buy | 1 sell — the side this row measures
    bar_step            NUMERIC(8,3)  NOT NULL,  -- the side's bar param at this step: the tail PERCENT (quantile families) or the band k in SIGMA (bollinger)
    is_shipped          BOOLEAN       NOT NULL,  -- TRUE = the step is on the family's production grid (a registered sub type's own bar); FALSE = an audit-only extension of it
    is_even             BOOLEAN       NOT NULL DEFAULT FALSE,  -- TRUE = the EVEN row (at most one per series, on its thin side)

    bar_def             JSONB         NOT NULL,  -- the step's bar definition, the engine's own bar_def (kind / tail_pct or k / window / shift)
    params              JSONB         NOT NULL,  -- the series' remaining rule params (window / axis / depth unit) + loosen: 'up' (a larger step is looser — tails) | 'down' (a smaller step is looser — sigma bands)

    n_cells             INTEGER       NOT NULL,  -- cells carrying a trigger in this step's band
    n_cells_pass        INTEGER       NOT NULL,  -- of them, cells clearing the side's evidence gate
    n_episodes          INTEGER       NOT NULL,  -- raw episode-first triggers in the band (pre-gate)
    n_fires             INTEGER       NOT NULL,  -- triggers in the passing cells (the BUY pooled tier applied)

    edge_bp             NUMERIC(12,4),            -- GATED sign-aligned forward blend, bp (NULL when no measurable trigger)
    hit_rate            NUMERIC(6,4),             -- GATED favorable share
    t_stat              NUMERIC(10,4),            -- GATED mean / standard error
    n_ungated           INTEGER       NOT NULL,  -- measurable triggers, EVERY cell of the band
    edge_ungated_bp     NUMERIC(12,4),            -- EVERY cell: the band's raw quality, bp
    hit_ungated         NUMERIC(6,4),
    n_wf                INTEGER       NOT NULL,  -- second-half triggers of the cells selected on the first half
    edge_wf_bp          NUMERIC(12,4),            -- the WALK-FORWARD edge, bp (the honest out-of-sample read)
    hit_wf              NUMERIC(6,4),

    n_fires_at_bar      INTEGER       NOT NULL,  -- the side's fires with its bar at this step (every step at least as deep)
    edge_at_bar_bp      NUMERIC(12,4),            -- the cumulative GATED edge, n-weighted
    edge_ungated_at_bar_bp NUMERIC(12,4),        -- the cumulative raw edge
    edge_wf_at_bar_bp   NUMERIC(12,4),            -- the cumulative walk-forward edge
    excess_wf_at_bar_bp NUMERIC(12,4),            -- the cumulative walk-forward edge beyond the same-period drift (buy: -drift; sell: +drift)

    stance              JSONB,                    -- even rows only: the stylized long/flat comparison {shipped, even, buy_hold}
    as_of               DATE          NOT NULL,  -- the family frame's data horizon the ladder was measured through
    computed_at         TIMESTAMPTZ   NOT NULL DEFAULT now(),

    CONSTRAINT pk_signal_side_balance PRIMARY KEY (sec_type, signal_type, series_sub_type, action, bar_step),
    CONSTRAINT chk_signal_side_balance_sec_type CHECK (sec_type BETWEEN 0 AND 2),
    CONSTRAINT chk_signal_side_balance_action CHECK (action IN (0, 1)),
    CONSTRAINT chk_signal_side_balance_step CHECK (
        bar_step > 0
        AND n_cells >= 0 AND n_cells_pass >= 0 AND n_cells_pass <= n_cells
        AND n_episodes >= 0 AND n_fires >= 0 AND n_fires <= n_episodes
        AND n_ungated >= 0 AND n_wf >= 0
        AND n_fires_at_bar >= n_fires
    )
);

-- The page's series pick + ladder fetch (one scope, every row).
CREATE INDEX IF NOT EXISTS ix_signal_side_balance_series
    ON analysis_signals.signal_side_balance (sec_type, signal_type, series_sub_type, action, bar_step);

COMMENT ON TABLE analysis_signals.signal_side_balance IS
  'Signal rules audit, the buy/sell side-balance LADDER — one row per side per bar step of a swept signal series (mov_rsi / bollinger / momentum / volatility / mfi): the step''s cells, gate pass rate, raw episodes and post-gate fires, its gated (in-sample), ungated and walk-forward edges, the cumulative view with the bar at that step, and the EVEN row (the thin side''s interpolated bar matching the other side''s shipped fires, with the stylized long/flat stance comparison). Current-state per scope, rewritten by python -m analysis.signal_rules_audit --balance.';
COMMENT ON COLUMN analysis_signals.signal_side_balance.series_sub_type IS
  'The SERIES anchor — the registered signal_sub_type code of the series'' deepest shipped step (rsi14_1pct anchors the rsi14 series, mom5_1pct the mom5 series, boll20_3std the bollinger band). The extended bar steps are audit-only vocabulary with no code of their own and hang under the anchor.';
COMMENT ON COLUMN analysis_signals.signal_side_balance.bar_step IS
  'The side''s bar param at this step: the tail PERCENT for the per-code adaptive quantile families, the band k in SIGMA for bollinger. The families nest, so the row''s own columns describe the BAND between this step and the next deeper one and the *_at_bar columns the whole side at this step.';
COMMENT ON COLUMN analysis_signals.signal_side_balance.is_even IS
  'TRUE on the EVEN row — at most one per series, on its thin side: the interpolated bar step at which n_fires_at_bar reaches the other side''s shipped total (linear inside the bracketing band). NULL-free series (a thin side that cannot reach the other inside the swept grid) carry none.';
COMMENT ON COLUMN analysis_signals.signal_side_balance.edge_wf_bp IS
  'The WALK-FORWARD edge, bp: cells selected on the FIRST half of the history (trigger year <= the split year) at the production gate, evaluated on the second half — the out-of-sample read of the gated population. edge_bp is the same population measured in sample (the gate selects on it), edge_ungated_bp every cell''s raw quality.';
COMMENT ON COLUMN analysis_signals.signal_side_balance.excess_wf_at_bar_bp IS
  'The cumulative walk-forward edge beyond the same-period unconditional drift (the frame''s mean forward blend): buy = edge - drift, sell = edge + drift. Positive = the signal beat simply holding through it; a sell with a negative edge_wf but a positive excess still avoided a below-drift stretch.';
COMMENT ON COLUMN analysis_signals.signal_side_balance.stance IS
  'Even rows only — the stylized LONG/FLAT stance per code (long from a buy fire at that close until the next sell fire): shipped = both sides at the shipped bars, even = the thin side at the bracketing LOOSER step, buy_hold = always long. Each carries exposure, sharpe, tot_ret_pct (the sum of daily stance returns over the scope), round_trips and avg_hold_days.';
