-- Custom SIGNALS — one security's fired events (each rule's trigger
-- day), newest first. The events are SPARSE by design — a row only
-- where the rule fired — and an event whose date sits far behind the
-- bars frontier is normal.
--
-- The breach-reading fields carry the trading-signals history contract's
-- names (the Short-Term Movs design the Custom page's history table
-- renders): signal / signal_reference / signal_excess (= value −
-- reference; NEGATIVE on every fire of the two gap rules — both sides
-- fire UNDER the bar, a small-body day; ema6_slope_deacceleration's
-- fires sit BEYOND its 1.0σ bar so its excess is POSITIVE; the trade's
-- direction is the action, never the excess sign) / signal_excess_pct
-- (the excess as % of the bar) / confidence (+ its pct display form:
-- since the 2026-12-13 MFE20 re-basis (user-directed: a trigger's
-- confidence should exceed 1.0%) the MEASURED MFE20 (integer bp) of
-- the fire's strength tier — the mean max favorable excursion within
-- 20 traded rows, always positive ≥ 194bp; the signed blend edge
-- stays the measured record on the rule row's rule_params.confidence
-- tiers (edge_bp). The 2026-12-12 basis measured the signed blend
-- edge and clamped it at the −200bp reject bar / the silent band —
-- no MFE tier can sit below either).
-- THE NO-ACTION RULE no_jump (sub type 6604, 2026-12-13) is the one
-- exception to "always positive": a close-to-close jump day beyond the
-- 4.5σ bar carries a BUY and a SELL row, both at the fixed NEGATIVE
-- marker −150 (the chip reads NO BUY / NO SELL — advice against the
-- action, never the inverse action); its excess is POSITIVE (the fires
-- sit BEYOND the bar), its cutoff_date the code's PREVIOUS jump day.
-- The ONE-SIDED no-action rules (sub types 6605..6609, 2026-12-13 —
-- the jump day resolved by its prior knowledge; no_panic_sell reads a
-- NON-jump day) write ONE row each — the action they advise against —
-- at the same fixed NEGATIVE marker −150 with a POSITIVE excess;
-- no_panic_sell's signal / reference / excess are the close's distance
-- BELOW its EMA6 in % against its 3% bar (every other rule's are σ).
--
-- Serves GET /api/analysis/signals/custom/history
-- args:
--   sec_type:        value smallint — static.label_dim 'sec_type' code
--   codes:           value text[] — the security's STORED code forms
--   sub_type_decode: fragment — labelDecodeSql('signal_sub_type', 's.signal_sub_type')
--   trend_decode:    fragment — labelDecodeSql('trend', 's.trend')
--   action_decode:   fragment — labelDecodeSql('action', 's.action')
    SELECT s.date,
           s.signal_sub_type,
           {{sub_type_decode}} AS signal_sub_type_label,
           s.action,
           {{action_decode}} AS action_label,
           s.trend,
           {{trend_decode}} AS trend_label,
           s.signal::float8 AS signal,
           s.signal_reference::float8 AS signal_reference,
           (s.signal - s.signal_reference)::float8 AS signal_excess,
           ((s.signal - s.signal_reference)
            / NULLIF(ABS(s.signal_reference), 0) * 100)::float8
               AS signal_excess_pct,
           s.confidence,
           (s.confidence / 100.0)::float8 AS confidence_pct,
           s.cutoff_date,
           s.stretch_days,
           s.side_share::float8 AS side_share
    FROM analysis_signals.custom_signals s
    WHERE s.sec_type = {{sec_type}}::smallint
      AND s.signal_type = 20
      AND s.code = ANY({{codes}}::text[])
    ORDER BY s.date DESC, s.action ASC
