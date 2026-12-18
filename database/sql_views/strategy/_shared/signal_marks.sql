-- Singleton strategy run — the SIGNAL MARKS the executed decisions'
-- plot overlays, derived READ-SIDE from the run's stored identity (no
-- new write surface; every historical run qualifies):
--   confidence 0 rows — a fired signal whose gate dim the run's
--     TRAINED kernel turned off (the family / individual custom rule
--     at resolved weight 0). The blend already treats these as zero
--     confidence (the bar lands at state inactive); the chart draws
--     them as the LIGHT buy/sell triangles.
--   negative-confidence rows — the NO-ACTION tier of the run's
--     families (the 2026-12-13-migrated no-action rule sub types +
--     the REJECT tier's negative rows); the chart draws them as the
--     veto crosses.
-- The off_families / off_custom_fires arrays come from the API
-- service's resolution of the run's params kernel gate map (the TS
-- mirror of strategy/factors_and_algos/_kernel/config.py
-- gate_weights_of: a non-empty map is a CLOSED world; a NEUTRAL /
-- untrained run passes empty arrays → no zero-confidence rows).
-- compounding dims are never off sources — the family's own dim
-- carries the event. Every leg mirrors the strategy pickup's
-- admission (_algo/analysis_source.py: is_in_portfolio FALSE,
-- buy/sell actions, the identity's OHLC span). Labels decode through
-- static.label_dim — the API payload carries strings, no TS decoding.
-- Consumed by services/strategy/kernel-marks.ts.
-- args:
--   seq_id: value bigint — the displayed run's strategy_identity.seq_id (the identity + span source)
--   families: value text[] — the run's signal_type NAMES (static.label_dim 'signal_type' labels)
--   off_families: value text[] — the family names the kernel turned OFF (resolved weight 0)
--   off_custom_subs: value int[] — the custom-rule sub types turned off, PARALLEL to off_custom_actions
--     (the per-side dims custom:<sub>:<side> — a pair per turned-off dim, since 2026-12-17)
--   off_custom_actions: value int[] — the 'action' codes turned off per sub (buy / sell), PARALLEL to off_custom_subs
WITH identity AS (
    SELECT si.code,
           si.start_date,
           si.end_date,
           (SELECT ld.code FROM static.label_dim ld
            WHERE ld.domain = 'sec_type' AND ld.label = si.sec_type) AS sec_type_code
    FROM strategy.strategy_identity si
    WHERE si.seq_id = {{seq_id}}::bigint
)
-- leg 1 — a regular family's fired event the kernel turned off
SELECT hs.date,
       (SELECT ld.label FROM static.label_dim ld
        WHERE ld.domain = 'action' AND ld.code = hs.action) AS action,
       (SELECT ld.label FROM static.label_dim ld
        WHERE ld.domain = 'signal_type' AND ld.code = hs.signal_type) AS family,
       (SELECT ld.label FROM static.label_dim ld
        WHERE ld.domain = 'signal_sub_type' AND ld.code = hs.signal_sub_type) AS sub_label,
       0 AS confidence
FROM analysis_signals.history_signals hs
JOIN identity i ON i.code = hs.code AND i.sec_type_code = hs.sec_type
WHERE hs.is_in_portfolio = FALSE
  AND hs.confidence >= 0
  AND hs.action IN (SELECT ld.code FROM static.label_dim ld
                    WHERE ld.domain = 'action' AND ld.label IN ('buy', 'sell'))
  AND hs.signal_type IN (SELECT ld.code FROM static.label_dim ld
                         WHERE ld.domain = 'signal_type'
                           AND ld.label = ANY({{off_families}}::text[]))
  AND hs.date >= i.start_date
  AND (i.end_date IS NULL OR hs.date <= i.end_date)

UNION ALL

-- leg 2 — a custom rule's fire whose per-side dim the kernel left at 0
-- (the (sub, action) PAIRS — a rule may trade one side while its other
-- side's dim sits at 0)
SELECT cs.date,
       (SELECT ld.label FROM static.label_dim ld
        WHERE ld.domain = 'action' AND ld.code = cs.action) AS action,
       (SELECT ld.label FROM static.label_dim ld
        WHERE ld.domain = 'signal_type' AND ld.code = cs.signal_type) AS family,
       (SELECT ld.label FROM static.label_dim ld
        WHERE ld.domain = 'signal_sub_type' AND ld.code = cs.signal_sub_type) AS sub_label,
       0 AS confidence
FROM analysis_signals.custom_signals cs
JOIN identity i ON i.code = cs.code AND i.sec_type_code = cs.sec_type
WHERE cs.confidence >= 0
  AND EXISTS (
        SELECT 1 FROM unnest({{off_custom_subs}}::smallint[],
                             {{off_custom_actions}}::smallint[]) oc(sub, act)
        WHERE oc.sub = cs.signal_sub_type AND oc.act = cs.action)
  AND cs.date >= i.start_date
  AND (i.end_date IS NULL OR cs.date <= i.end_date)

UNION ALL

-- leg 3 — the families' no-action / reject marks (negative confidence)
SELECT hs.date,
       (SELECT ld.label FROM static.label_dim ld
        WHERE ld.domain = 'action' AND ld.code = hs.action) AS action,
       (SELECT ld.label FROM static.label_dim ld
        WHERE ld.domain = 'signal_type' AND ld.code = hs.signal_type) AS family,
       (SELECT ld.label FROM static.label_dim ld
        WHERE ld.domain = 'signal_sub_type' AND ld.code = hs.signal_sub_type) AS sub_label,
       hs.confidence
FROM analysis_signals.history_signals hs
JOIN identity i ON i.code = hs.code AND i.sec_type_code = hs.sec_type
WHERE hs.is_in_portfolio = FALSE
  AND hs.confidence < 0
  AND hs.action IN (SELECT ld.code FROM static.label_dim ld
                    WHERE ld.domain = 'action' AND ld.label IN ('buy', 'sell'))
  AND hs.signal_type IN (SELECT ld.code FROM static.label_dim ld
                         WHERE ld.domain = 'signal_type'
                           AND ld.label = ANY({{families}}::text[]))
  AND hs.date >= i.start_date
  AND (i.end_date IS NULL OR hs.date <= i.end_date)

ORDER BY 1, 3, 4
