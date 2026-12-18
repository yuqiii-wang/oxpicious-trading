-- ============================================================================
--  Signal rules audit — the COMPOUNDING axis, per ORDERED PAIR (current
--  state)
--  Table: analysis_signals.signal_compounding_pairs_audit — one row per
--  sec_type per ORDERED family pair (bearer A × partner B): the pair
--  rules "<signal-1> + <signal-2>" A's twins carry for that partner and
--  their evidence aggregates. The pair-grain companion of
--  signal_compounding_audit (the family census) — the same current-state
--  grain: no period, purged + rewritten every run.
--
--  Population: the pairs arrays of analysis_signals.signal_rules'
--  co-fire twins (is_compounding TRUE, is_in_portfolio FALSE, action
--  IN (buy, sell)), unnested from rule_params.compounding.pairs[].
--  partner_signal_type is the partner family's static.label_dim
--  'signal_type' code (the pairs carry the family LABEL; the audit maps
--  it through the family registry — an unknown label's pairs are
--  skipped and logged).
--
--  Populated by analysis.signal_rules_audit (CompoundingAuditStep) —
--  read by the Signal Rules Audit page's COMPOUNDING section (the pair
--  expansion).
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Current-state per-pair census of the compounding axis — one row per bearer family × partner family: the pair rules the bearer's co-fire twins carry for that partner with their with/without population means and the lift over the valid pairs; the pair expansion of the Signal Rules Audit page's compounding section.
-- tags: signal rules audit, 信号规则审计, compounding, 复合信号, pair rules, 成对规则, bearer, 载体, partner, 伙伴, lift, 提升, co-fire, 共同触发


CREATE TABLE IF NOT EXISTS analysis_signals.signal_compounding_pairs_audit (
    sec_type               SMALLINT      NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock
    signal_type            SMALLINT      NOT NULL,  -- label code (static.label_dim 'signal_type'): the BEARER family (the cell that fires)
    partner_signal_type    SMALLINT      NOT NULL,  -- label code (static.label_dim 'signal_type'): the PARTNER family whose same-side fire the pair reads
    n_pairs                INTEGER       NOT NULL,  -- pair rules the bearer's twins carry for this partner
    n_pairs_valid          INTEGER       NOT NULL,  -- pairs whose pair-grain verdict passed (valid TRUE)
    mean_with_dir_ave_pct  DOUBLE PRECISION,        -- mean with-population dir_ave_pct over the VALID pairs
    mean_without_dir_ave_pct DOUBLE PRECISION,      -- mean without-population (rest) dir_ave_pct over the VALID pairs
    mean_lift_pct          DOUBLE PRECISION,        -- mean (with − without) over the VALID pairs — the pair's lift
    beat_share             DOUBLE PRECISION,        -- share of VALID pairs where "with" beats "without"
    n_option_pairs         INTEGER       NOT NULL,  -- pairs riding the options co-fire window (window_rows > 0)
    computed_at            TIMESTAMPTZ   NOT NULL DEFAULT now(),

    CONSTRAINT pk_signal_compounding_pairs_audit PRIMARY KEY (sec_type, signal_type, partner_signal_type),
    CONSTRAINT chk_signal_compounding_pairs_audit_sec_type CHECK (sec_type BETWEEN 0 AND 2),
    CONSTRAINT chk_signal_compounding_pairs_audit_counts CHECK (
        n_pairs >= 0 AND n_pairs_valid >= 0 AND n_pairs_valid <= n_pairs
        AND n_option_pairs >= 0 AND n_option_pairs <= n_pairs
    )
);

CREATE INDEX IF NOT EXISTS ix_signal_compounding_pairs_audit_sec
    ON analysis_signals.signal_compounding_pairs_audit (sec_type, signal_type, partner_signal_type);

COMMENT ON TABLE analysis_signals.signal_compounding_pairs_audit IS
  'Signal rules audit, COMPOUNDING axis per ORDERED pair — one row per sec_type per bearer family × partner family: the pair rules ("<signal-1> + <signal-2>") the bearer''s co-fire twins carry for that partner, unnested from rule_params.compounding.pairs[], with their with/without population means and the lift over the valid pairs. CURRENT-STATE grain — no period; purged + rewritten every run by python -m analysis.signal_rules_audit.';

COMMENT ON COLUMN analysis_signals.signal_compounding_pairs_audit.mean_with_dir_ave_pct IS
  'Mean of the pairs'' with-population dir_ave_pct over the VALID pairs — the cell''s measured forward edge on the day-sides THIS partner fired the same side.';
COMMENT ON COLUMN analysis_signals.signal_compounding_pairs_audit.mean_without_dir_ave_pct IS
  'Mean of the pairs'' without-population (rest) dir_ave_pct over the VALID pairs — the cell''s edge WITHOUT this partner (the comparison the lift reads against).';
COMMENT ON COLUMN analysis_signals.signal_compounding_pairs_audit.mean_lift_pct IS
  'Mean (with − without) dir_ave_pct over the VALID pairs — the pair''s compounding lift; positive = the partner compounds.';
COMMENT ON COLUMN analysis_signals.signal_compounding_pairs_audit.n_option_pairs IS
  'Pairs riding the OPTIONS CO-FIRE WINDOW (window_rows > 0): the bearer or the partner is an options family — the partner''s same-side signal may lie within the prior N traded rows, not the same day.';
