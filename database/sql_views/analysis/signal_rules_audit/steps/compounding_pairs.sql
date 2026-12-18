-- The compounding audit's PAIR population: the pairs arrays of the
-- co-fire twins (signal_rules is_compounding TRUE) unnested — one row
-- per (twin cell, partner entry). partner_label is the partner family's
-- LABEL string as the compounding pass recorded it; the audit maps it
-- to the static.label_dim 'signal_type' code in pandas through the
-- family registry (an unknown label's pairs are skipped and logged).
-- "with" = the cell's triggers on the day-sides the partner family
-- fired the same side; "without" (rest) = the cell's triggers WITHOUT
-- that family. window_rows > 0 marks the OPTIONS CO-FIRE WINDOW (the
-- partner's same-side signal within the prior N traded rows).
-- args:
--   sec_type: value smallint — the audit's security scope (0=etf 1=index 2=stock)
SELECT r.sec_type,
       r.signal_type,
       p->>'family'                        AS partner_label,
       (p->>'n')::int4                     AS n,
       (p->>'dir_ave_pct')::float8         AS with_dir_ave_pct,
       (p->'rest'->>'dir_ave_pct')::float8 AS without_dir_ave_pct,
       (p->>'passed')::boolean             AS passed,
       (p->>'valid')::boolean              AS valid,
       COALESCE((p->>'window_rows')::int4, 0) AS window_rows
FROM analysis_signals.signal_rules r
CROSS JOIN LATERAL jsonb_array_elements(r.rule_params->'compounding'->'pairs') p
WHERE r.sec_type = {{sec_type}}::smallint
  AND r.is_in_portfolio = FALSE
  AND r.is_compounding
  AND r.action IN (0, 1)
