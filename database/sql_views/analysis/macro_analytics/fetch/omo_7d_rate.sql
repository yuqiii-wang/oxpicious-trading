-- Macro analytics pipeline (analysis.macro_analytics) — the 7D OMO
-- reverse-repo operation days with their rate: the event series of the
-- policy events table (macro_policy_events).
-- The 7D leg only (the debt_ncd_policy_spread definition): the 14D
-- cross-period legs carry their own (7D + ~15bp) rate; since the
-- 2026-06 overnight tool a 7D operation may come with a blank tenor label
-- (omo_rate set, omo_rate_1d empty), while an overnight-only operation
-- carries omo_rate_1d and no omo_rate.
-- args: none
    SELECT extract(epoch from o.date)::float8 AS date_epoch,
           o.omo_rate::float8                AS omo_rate_7d
    FROM stats.debt_omo o
    WHERE o.omo_rate IS NOT NULL
      AND (o.omo_tenor_label = '7D'
           OR (coalesce(o.omo_tenor_label, '') = '' AND o.omo_rate_1d IS NULL))
    ORDER BY o.date
