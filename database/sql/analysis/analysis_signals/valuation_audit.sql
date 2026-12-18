-- ============================================================================
--  Signal rules audit — the CONTINUOUS VALUATION rules' per-year audit
--  Table: analysis_signals.valuation_audit — one row per sec_type per
--  YEAR period per valuation rule (type × sub type) per TARGET ×
--  HORIZON: the rule's month-end forecast runs audited for their side
--  balance and their side SEPARATION.
--
--  Population: analysis_signals.valuation_performance (the dated
--  month-end forecast runs of analysis.analysis_signals.valuation —
--  equity sec_types 0/1/2 only; industry / exchange / debt curves are
--  not audited here). A run belongs to the year of its RUN DATE (the
--  month end the forecast was made on).
--
--  Two blocks per row:
--    census    (n_curves / n_runs / per-side run counts) — grain
--              (sec_type, period, type, sub): REPEATED across the
--              (target, horizon) rows of the same rule by construction;
--              readers take it from any row of the group.
--    separation (grain includes target + horizon) — over the codes
--              with COMPLETE windows on BOTH sides (fwd_rows >=
--              horizon_rows): does the CHEAP side's forward high beat
--              the EXPENSIVE side's (and the expensive side's forward
--              low sit below the cheap side's)? The 2026-12-06
--              valuation study's reading, re-measured per period — the
--              share climbs with the horizon; the newest year's windows
--              are mostly live and read 0 codes.
--
--  Incremental contract (analysis.signal_rules_audit): a COMPLETE year
--  computes once; the trailing current year + --grace-years complete
--  years recompute every run (the live windows extend as rows arrive);
--  --force truncates the table. Runs may keep arriving into past years
--  (the evaluation re-measures every month end) — the grace years
--  absorb that.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Per-year audit of the continuous valuation rules — each valuation type/sub's month-end forecast runs split by the side in force (cheap/expensive) and re-measured for side separation: over codes with complete windows on both sides, the share where the cheap side's forward high beats the expensive side's and the expensive side's forward low sits below the cheap side's, per target and horizon.
-- tags: signal rules audit, 信号规则审计, valuation, 估值, forecast runs, 预测运行, side separation, 多空分离, cheap, 低估, expensive, 高估, forward extremes, 前向极值, month end, 月末


CREATE TABLE IF NOT EXISTS analysis_signals.valuation_audit (
    sec_type          SMALLINT      NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock
    period            SMALLINT      NOT NULL,  -- calendar year of the RUN DATE (the month end the forecast was made on)
    period_start      DATE          NOT NULL,  -- period start (Jan 1 of the year)
    period_end        DATE          NOT NULL,  -- period end (Dec 31 of the year)
    valuation_type      SMALLINT    NOT NULL,  -- label code (static.label_dim 'valuation_type'): 0=pe 1=spread_treasury 2=spread_policy 3=pe_ratio 4=equity_bond_premium 5=bond_equity_premium
    valuation_sub_type  SMALLINT    NOT NULL,  -- label code (static.label_dim 'valuation_sub_type'): 0=level
    target            SMALLINT      NOT NULL,  -- label code (static.label_dim 'valuation_target'): 0=curve 1=underlying
    horizon           SMALLINT      NOT NULL,  -- label code (static.label_dim 'valuation_horizon'): 0=1y 1=2y 2=3y 3=5y
    n_curves          INTEGER       NOT NULL,  -- CENSUS (repeated across target/horizon rows): distinct codes with any run of the rule in the period
    n_runs            INTEGER       NOT NULL,  -- CENSUS (repeated): month-end runs of the rule in the period
    n_cheap           INTEGER       NOT NULL,  -- CENSUS (repeated): runs with the cheap side in force (valuation_side 0)
    n_expensive       INTEGER       NOT NULL,  -- CENSUS (repeated): runs with the expensive side in force (valuation_side 1)
    n_side_null       INTEGER       NOT NULL,  -- CENSUS (repeated): runs with neither side in force (side NULL)
    n_sep_codes       INTEGER,                 -- codes with COMPLETE windows (fwd_rows >= horizon_rows) on BOTH sides at this (target, horizon); 0..NULL when none
    sep_high_share    DOUBLE PRECISION,        -- share of n_sep_codes where the CHEAP side's mean fwd_high > the EXPENSIVE side's (cheap wins the high)
    sep_low_share     DOUBLE PRECISION,        -- share of n_sep_codes where the EXPENSIVE side's mean fwd_low < the CHEAP side's (expensive wins the low)
    mean_high_cheap   DOUBLE PRECISION,        -- pooled mean fwd_high of the cheap side's complete windows (curve change unit: % chg / bp)
    mean_high_expensive DOUBLE PRECISION,      -- pooled mean fwd_high of the expensive side's complete windows
    mean_low_cheap    DOUBLE PRECISION,        -- pooled mean fwd_low of the cheap side's complete windows
    mean_low_expensive DOUBLE PRECISION,       -- pooled mean fwd_low of the expensive side's complete windows
    computed_at       TIMESTAMPTZ   NOT NULL DEFAULT now(),

    CONSTRAINT pk_valuation_audit PRIMARY KEY (sec_type, period, valuation_type, valuation_sub_type, target, horizon),
    CONSTRAINT chk_valuation_audit_sec_type CHECK (sec_type BETWEEN 0 AND 2),
    CONSTRAINT chk_valuation_audit_axes CHECK (target BETWEEN 0 AND 1 AND horizon BETWEEN 0 AND 3),
    CONSTRAINT chk_valuation_audit_census CHECK (
        n_curves >= 0 AND n_runs >= 0 AND n_cheap >= 0 AND n_expensive >= 0
        AND n_side_null >= 0 AND n_cheap + n_expensive + n_side_null <= n_runs
    )
);

CREATE INDEX IF NOT EXISTS ix_valuation_audit_period
    ON analysis_signals.valuation_audit (sec_type, period DESC, valuation_type, valuation_sub_type);

COMMENT ON TABLE analysis_signals.valuation_audit IS
  'Signal rules audit, the CONTINUOUS VALUATION rules per year — one row per sec_type per year period per valuation rule (type × sub type) per target (curve/underlying) × horizon (1y/2y/3y/5y): the rule''s month-end forecast runs (analysis_signals.valuation_performance) split by the side in force (cheap/expensive) and re-measured for side separation — over codes with complete windows on both sides, the share where the cheap side''s forward high beats the expensive side''s (and the expensive side''s forward low sits below the cheap side''s). Census block repeated across the target/horizon rows of a rule by construction. Populated by python -m analysis.signal_rules_audit.';

COMMENT ON COLUMN analysis_signals.valuation_audit.period IS
  'Calendar year of the RUN DATE (the month end the forecast was made on) — what did the rule say at that month end; the newest year''s separation reads 0 codes (the windows are live).';
COMMENT ON COLUMN analysis_signals.valuation_audit.sep_high_share IS
  'Share of n_sep_codes where the CHEAP side''s mean forward high beats the EXPENSIVE side''s — the valuation study''s separation reading, re-measured per period per target per horizon; NULL when no code carries complete windows on both sides.';
COMMENT ON COLUMN analysis_signals.valuation_audit.n_curves IS
  'CENSUS block (repeated across the target/horizon rows of the same rule): distinct codes with any month-end run of the rule in the period.';
