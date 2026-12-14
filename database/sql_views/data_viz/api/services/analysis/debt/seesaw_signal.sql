-- Debt analytics — ONE series' (curve × tenor) STOCK-BOND SEE-SAW
-- signal rows (analysis.debt_seesaw_signal, analysis.debt_analytics):
-- the yield, the equity driver's state (RSI / its top-tail bar / the
-- blow-off flag), the see-saw corr gauges, the trailing-year level
-- gauges (pos / dlo / the REGULAR band high — the prior-252 90th pct)
-- and the rule-class event machine (BUY the yield-high turn ladder —
-- the year-band turn graded deep plus the quarter-band turn; SELL the
-- driver blow-off episode-first in the gated bottom-third zone,
-- 2026-12-13 density study) — the Short-Term Movs debt panel's
-- Stock-Bond See-Saw type renders THESE rows (the PolicyBoundStep
-- precedent: the computation lives in the pipeline, the UI maps). The
-- stance / event columns decode through the label_dim 'action' index
-- (0 buy | 1 sell); event_rule through 'debt_ss_rule'.
-- Serves GET /api/analysis/debt/seesaw-signal
-- args:
--   code: value text — the curve key (static.debt_classification.code)
--   tenor: value smallint — the 'bond_tenor' label code
--   stance_decode: fragment — labelDecodeSql('action', 's.stance')
--   event_decode: fragment — labelDecodeSql('action', 's.event_action')
--   rule_decode: fragment — labelDecodeSql('debt_ss_rule', 's.event_rule')
    SELECT s.date,
           s.yield_pct,
           s.driver_code,
           s.driver_rsi,
           s.driver_rsi_bar,
           s.driver_blowoff,
           s.seesaw_c60,
           s.seesaw_c120,
           s.yield_pos,
           s.yield_dlo_bp,
           s.band_hi_pct,
           s.hi_streak,
           s.high_run,
           s.hi_turn,
           {{stance_decode}} AS stance,
           {{event_decode}}  AS event_action,
           {{rule_decode}}   AS event_rule
    FROM analysis.debt_seesaw_signal s
    WHERE s.curve = {{code}}::text
      AND s.tenor = {{tenor}}::smallint
    ORDER BY s.date ASC
