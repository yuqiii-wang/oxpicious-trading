-- ============================================================================
--  Signal rules audit — the CONTINUOUS RISK rules' per-year audit
--  Table: analysis_signals.risk_audit — one row per sec_type per YEAR
--  period per risk rule (type × sub type) per TARGET × HORIZON: the
--  rule's month-end forecast runs audited for their side balance and
--  their side SEPARATION. The structural twin of valuation_audit (the
--  risk tier's own type / sub / side domains — sides are the generic
--  HIGH / LOW positional pair).
--
--  Population: analysis_signals.risk_performance (the dated month-end
--  forecast runs of analysis.analysis_signals.risks — equity sec_types
--  0/1/2 only; industry / exchange curves are not audited here). A run
--  belongs to the year of its RUN DATE (the month end the forecast was
--  made on).
--
--  Two blocks per row:
--    census    (n_curves / n_runs / per-side run counts) — grain
--              (sec_type, period, type, sub): REPEATED across the
--              (target, horizon) rows of the same rule by construction.
--    separation (grain includes target + horizon) — over the codes
--              with COMPLETE windows on BOTH sides (fwd_rows >=
--              horizon_rows): does the HIGH side's forward high beat
--              the LOW side's (and the LOW side's forward low sit below
--              the high side's)? The HIGH end is the rule's leveraged /
--              steepest reading (the document's leveraged_end); the
--              separation states how far apart the two positional
--              extremes actually ran.
--
--  Incremental contract: a COMPLETE year computes once; the trailing
--  current year + --grace-years complete years recompute every run; --
--  force truncates the table.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Per-year audit of the continuous risk rules — each risk type/sub's month-end forecast runs split by the positional side in force (high/low) and re-measured for side separation: over codes with complete windows on both sides, the share where the high side's forward high beats the low side's and the low side's forward low sits below the high side's, per target and horizon.
-- tags: signal rules audit, 信号规则审计, risk, 风险, forecast runs, 预测运行, side separation, 两侧分离, high, 高位, low, 低位, forward extremes, 前向极值, month end, 月末


CREATE TABLE IF NOT EXISTS analysis_signals.risk_audit (
    sec_type          SMALLINT      NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock
    period            SMALLINT      NOT NULL,  -- calendar year of the RUN DATE (the month end the forecast was made on)
    period_start      DATE          NOT NULL,  -- period start (Jan 1 of the year)
    period_end        DATE          NOT NULL,  -- period end (Dec 31 of the year)
    risk_type         SMALLINT      NOT NULL,  -- label code (static.label_dim 'risk_type'): 0=margin 1=roof_floor_gap
    risk_sub_type     SMALLINT      NOT NULL,  -- label code (static.label_dim 'risk_sub_type'): margin.balance / roof_floor_gap's range_position_{60,120,252,504}d + slope_{60,120,252,504}d
    target            SMALLINT      NOT NULL,  -- label code (static.label_dim 'risk_target'): 0=curve 1=underlying
    horizon           SMALLINT      NOT NULL,  -- label code (static.label_dim 'risk_horizon'): 0=1y 1=2y 2=3y 3=5y
    n_curves          INTEGER       NOT NULL,  -- CENSUS (repeated across target/horizon rows): distinct codes with any run of the rule in the period
    n_runs            INTEGER       NOT NULL,  -- CENSUS (repeated): month-end runs of the rule in the period
    n_high            INTEGER       NOT NULL,  -- CENSUS (repeated): runs with the high side in force (risk_side 0)
    n_low             INTEGER       NOT NULL,  -- CENSUS (repeated): runs with the low side in force (risk_side 1)
    n_side_null       INTEGER       NOT NULL,  -- CENSUS (repeated): runs with neither side in force (side NULL)
    n_sep_codes       INTEGER,                 -- codes with COMPLETE windows (fwd_rows >= horizon_rows) on BOTH sides at this (target, horizon)
    sep_high_share    DOUBLE PRECISION,        -- share of n_sep_codes where the HIGH side's mean fwd_high > the LOW side's (the high end ran further up)
    sep_low_share     DOUBLE PRECISION,        -- share of n_sep_codes where the LOW side's mean fwd_low < the HIGH side's (the low end ran further down)
    mean_high_high    DOUBLE PRECISION,        -- pooled mean fwd_high of the HIGH side's complete windows
    mean_high_low     DOUBLE PRECISION,        -- pooled mean fwd_high of the LOW side's complete windows
    mean_low_high     DOUBLE PRECISION,        -- pooled mean fwd_low of the HIGH side's complete windows
    mean_low_low      DOUBLE PRECISION,        -- pooled mean fwd_low of the LOW side's complete windows
    computed_at       TIMESTAMPTZ   NOT NULL DEFAULT now(),

    CONSTRAINT pk_risk_audit PRIMARY KEY (sec_type, period, risk_type, risk_sub_type, target, horizon),
    CONSTRAINT chk_risk_audit_sec_type CHECK (sec_type BETWEEN 0 AND 2),
    CONSTRAINT chk_risk_audit_axes CHECK (target BETWEEN 0 AND 1 AND horizon BETWEEN 0 AND 3),
    CONSTRAINT chk_risk_audit_census CHECK (
        n_curves >= 0 AND n_runs >= 0 AND n_high >= 0 AND n_low >= 0
        AND n_side_null >= 0 AND n_high + n_low + n_side_null <= n_runs
    )
);

CREATE INDEX IF NOT EXISTS ix_risk_audit_period
    ON analysis_signals.risk_audit (sec_type, period DESC, risk_type, risk_sub_type);

COMMENT ON TABLE analysis_signals.risk_audit IS
  'Signal rules audit, the CONTINUOUS RISK rules per year — one row per sec_type per year period per risk rule (type × sub type) per target (curve/underlying) × horizon (1y/2y/3y/5y): the rule''s month-end forecast runs (analysis_signals.risk_performance) split by the positional side in force (high/low) and re-measured for side separation — over codes with complete windows on both sides, the share where the high side''s forward high beats the low side''s (and the low side''s forward low sits below the high side''s). Census block repeated across the target/horizon rows of a rule by construction. Populated by python -m analysis.signal_rules_audit.';

COMMENT ON COLUMN analysis_signals.risk_audit.period IS
  'Calendar year of the RUN DATE (the month end the forecast was made on) — what did the rule say at that month end; the newest year''s separation reads 0 codes (the windows are live).';
COMMENT ON COLUMN analysis_signals.risk_audit.sep_high_share IS
  'Share of n_sep_codes where the HIGH side''s mean forward high beats the LOW side''s — how far apart the two positional extremes ran; the HIGH end is the rule''s leveraged / steepest reading. NULL when no code carries complete windows on both sides.';
COMMENT ON COLUMN analysis_signals.risk_audit.n_curves IS
  'CENSUS block (repeated across the target/horizon rows of the same rule): distinct codes with any month-end run of the rule in the period.';
