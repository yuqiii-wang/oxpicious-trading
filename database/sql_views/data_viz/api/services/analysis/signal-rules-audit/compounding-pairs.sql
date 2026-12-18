-- serves: GET /api/analysis/signals-audit/compounding-pairs?sec_type=index
-- The COMPOUNDING axis per ORDERED pair (CURRENT-STATE — no period):
-- one row per bearer family × partner family — the pair rules
-- "<signal-1> + <signal-2>" the bearer's twins carry for that partner,
-- with their with/without population means and the lift over the VALID
-- pairs. The compounding census table's row-expansion feed.
-- args:
--   sec_type: value smallint — the audit's security scope (0=etf 1=index 2=stock)
--   signal_type_decode: fragment — labelDecodeSql("signal_type", "p.signal_type")
--   partner_decode: fragment — labelDecodeSql("signal_type", "p.partner_signal_type")
SELECT p.sec_type,
       p.signal_type,
       {{signal_type_decode}}       AS signal_type_label,
       p.partner_signal_type,
       {{partner_decode}}           AS partner_signal_type_label,
       p.n_pairs,
       p.n_pairs_valid,
       p.mean_with_dir_ave_pct,
       p.mean_without_dir_ave_pct,
       p.mean_lift_pct,
       p.beat_share,
       p.n_option_pairs,
       p.computed_at
FROM analysis_signals.signal_compounding_pairs_audit p
WHERE p.sec_type = {{sec_type}}::smallint
ORDER BY p.mean_lift_pct DESC NULLS LAST, p.n_pairs DESC
