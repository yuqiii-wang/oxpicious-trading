-- serves: GET /api/analysis/signals-audit/compounding?sec_type=index
-- The COMPOUNDING axis census (CURRENT-STATE — no period; as of the
-- last audit run): one row per family — its co-fire twins beside the
-- plain bearer cells, the twins' latest measured snapshots and the
-- pair-rule aggregates (a pair's "with" population = the cell's
-- triggers on the day-sides the partner family fired the same side;
-- "without" = the rest; the lift reads the VALID pairs).
-- args:
--   sec_type: value smallint — the audit's security scope (0=etf 1=index 2=stock)
--   signal_type_decode: fragment — labelDecodeSql("signal_type", "c.signal_type")
SELECT c.sec_type,
       c.signal_type,
       {{signal_type_decode}} AS signal_type_label,
       c.n_plain_cells,
       c.plain_dir_ave_pct,
       c.n_twin_cells,
       c.n_twin_valid,
       c.twin_dir_ave_pct,
       c.twin_hit_rate,
       c.n_pairs,
       c.n_pairs_valid,
       c.pair_lift_pct,
       c.pair_beat_share,
       c.n_option_pairs,
       c.as_of,
       c.computed_at
FROM analysis_signals.signal_compounding_audit c
WHERE c.sec_type = {{sec_type}}::smallint
ORDER BY c.n_twin_cells DESC, c.signal_type
