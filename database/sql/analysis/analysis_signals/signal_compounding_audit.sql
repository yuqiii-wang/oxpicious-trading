-- ============================================================================
--  Signal rules audit — the COMPOUNDING axis census (current state)
--  Table: analysis_signals.signal_compounding_audit — one row per
--  sec_type per signal FAMILY: the family's co-fire twins beside their
--  plain bearer cells, and the twins' PAIR RULES aggregated
--  (rule_params.compounding.pairs[] — the "<signal-1> + <signal-2>"
--  evidence entries of the 2026-12-15 co-fire study).
--
--  Population (CURRENT STATE — the side-balance ladder's grain, not the
--  year census'): analysis_signals.signal_rules standalone trading tier
--  (is_in_portfolio = FALSE, action IN (buy, sell)) — the plain bearer
--  cells (is_compounding FALSE, is_valid TRUE) and their co-fire twins
--  (is_compounding TRUE, the twin's own is_valid verdict) — plus each
--  cell's LATEST dated snapshot from history_signal_performance (the
--  same key with is_compounding matched, max(date)). Twins exist only
--  since 2026-12-15, so a per-year split would be one year — the table
--  carries no period; every run purges + rewrites the scope and
--  computed_at stamps the run.
--
--  A pair entry's evidence: "with" = the cell's triggers on the
--  (code, date) day-sides the partner family fired the same side;
--  "without" (rest) = the cell's triggers WITHOUT that family — the
--  comparison the compounding claim reads against. Options pairs
--  (bearer or partner in the options families) ride the OPTIONS CO-FIRE
--  WINDOW — the partner's same-side signal within the prior N traded
--  rows (window_rows > 0); regular pairs are same-day (0).
--
--  Populated by analysis.signal_rules_audit (CompoundingAuditStep) —
--  read by the Signal Rules Audit page's COMPOUNDING section.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Current-state census of each signal family's compounding axis — its co-fire twins (signal_rules is_compounding) beside the plain bearer cells, the twins' latest measured snapshots, and the pair-rule aggregates (a pair's with/without populations and the mean lift over the valid pairs); the Signal Rules Audit page's compounding section.
-- tags: signal rules audit, 信号规则审计, compounding, 复合信号, co-fire, 共同触发, twin, 孪生规则, pair rules, 成对规则, lift, 提升, options co-fire window, 期权共发窗口, signal family, 信号家族


CREATE TABLE IF NOT EXISTS analysis_signals.signal_compounding_audit (
    sec_type         SMALLINT         NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock
    signal_type      SMALLINT         NOT NULL,  -- label code (static.label_dim 'signal_type'): the BEARER family
    n_plain_cells    INTEGER          NOT NULL,  -- the family's plain trading cells (is_compounding FALSE, is_valid TRUE) — the twin bearers
    plain_dir_ave_pct DOUBLE PRECISION,          -- mean dir_ave_pct of the bearers' LATEST snapshots (NULL: no snapshots yet)
    n_twin_cells     INTEGER          NOT NULL,  -- the family's co-fire twins (is_compounding TRUE)
    n_twin_valid     INTEGER          NOT NULL,  -- twins whose OWN verdict passed (is_valid TRUE)
    twin_dir_ave_pct DOUBLE PRECISION,           -- mean dir_ave_pct of the twins' latest snapshots (the co-fire population's measured edge)
    twin_hit_rate    DOUBLE PRECISION,           -- mean hit_rate of the twins' latest snapshots
    n_pairs          INTEGER          NOT NULL,  -- pair rules carried by the family's twins (rule_params.compounding.pairs[])
    n_pairs_valid    INTEGER          NOT NULL,  -- pairs whose pair-grain verdict passed (valid TRUE)
    pair_lift_pct    DOUBLE PRECISION,           -- mean (with − without) dir_ave_pct over the VALID pairs — the compounding lift
    pair_beat_share  DOUBLE PRECISION,           -- share of VALID pairs where "with" beats "without"
    n_option_pairs   INTEGER          NOT NULL,  -- pairs across the options co-fire window (window_rows > 0)
    as_of            DATE,                       -- the twins' compounding evidence as-of (max block as_of; NULL: no twins)
    computed_at      TIMESTAMPTZ      NOT NULL DEFAULT now(),

    CONSTRAINT pk_signal_compounding_audit PRIMARY KEY (sec_type, signal_type),
    CONSTRAINT chk_signal_compounding_audit_sec_type CHECK (sec_type BETWEEN 0 AND 2),
    CONSTRAINT chk_signal_compounding_audit_counts CHECK (
        n_plain_cells >= 0 AND n_twin_cells >= 0 AND n_twin_valid >= 0
        AND n_twin_valid <= n_twin_cells
        AND n_pairs >= 0 AND n_pairs_valid >= 0 AND n_pairs_valid <= n_pairs
        AND n_option_pairs >= 0 AND n_option_pairs <= n_pairs
    )
);

CREATE INDEX IF NOT EXISTS ix_signal_compounding_audit_sec
    ON analysis_signals.signal_compounding_audit (sec_type, signal_type);

COMMENT ON TABLE analysis_signals.signal_compounding_audit IS
  'Signal rules audit, COMPOUNDING axis census — one row per sec_type per signal family: the co-fire twins (signal_rules is_compounding TRUE, the 2026-12-15 axis) beside their plain bearer cells, the twins'' latest measured snapshots (history_signal_performance, same key, is_compounding matched) and the twins'' pair-rule aggregates (rule_params.compounding.pairs[]: with = the cell''s triggers on the days the partner family fired the same side, without = the rest). CURRENT-STATE grain — no period; purged + rewritten every run by python -m analysis.signal_rules_audit.';

COMMENT ON COLUMN analysis_signals.signal_compounding_audit.n_plain_cells IS
  'The family''s plain trading cells (is_compounding FALSE, is_valid TRUE, is_in_portfolio FALSE) — the cells a twin may bear; a family with no twins still carries its plain cells here.';
COMMENT ON COLUMN analysis_signals.signal_compounding_audit.pair_lift_pct IS
  'Mean (with − without) dir_ave_pct over the family''s VALID pairs — how much the partner family''s same-side co-fire lifts the cell''s measured forward edge; read against plain_dir_ave_pct (the cell''s own population).';
COMMENT ON COLUMN analysis_signals.signal_compounding_audit.n_option_pairs IS
  'Pairs riding the OPTIONS CO-FIRE WINDOW (pair window_rows > 0 — the partner''s same-side signal within the prior N traded rows of the code, not the same day): the bearer or the partner is an options family.';
COMMENT ON COLUMN analysis_signals.signal_compounding_audit.as_of IS
  'The twins'' compounding evidence as-of (the max rule_params.compounding.as_of of the family''s twins) — the day grid the co-fire populations were measured on.';
