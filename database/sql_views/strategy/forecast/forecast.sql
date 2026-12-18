-- The Strategy → Forecast page read: strategy.forecast_next_day rows
-- for a sec_type, bounded to one code when given and to the LATEST
-- anchor date per code when no explicit anchor is given (the page's
-- default view). The stored vocabularies are SMALLINT label codes —
-- decoded here through static.label_dim (never CASE). Serves
-- GET /api/strategy/forecast.
--
-- Row grain: trigger_no 0 is the scenario's DECISION row — the singleton
-- strategy's consolidated verdict (action, confidence, kernel state and
-- scores, the execution reading, the __MIX__ evidence and the model
-- config it was made under); 1..n carry one CONSTITUENT family event
-- each (its breach evidence, its gate share and what it added to the
-- gate). A decision row with model_config NULL is a row of the retired
-- rule-cell logic (before 2026-12-14) — the page flags it as legacy.
-- args:
--   direction_decode: fragment — labelDecodeSql("forecast_direction", "f.direction")
--   signal_type_decode: fragment — labelDecodeSql("signal_type", "f.signal_type")
--   sub_type_decode: fragment — labelDecodeSql("signal_sub_type", "f.signal_sub_type")
--   action_decode: fragment — labelDecodeSql("action", "f.action")
--   kernel_state_decode: fragment — labelDecodeSql("kernel_state", "f.kernel_state")
--   trend_decode: fragment — labelDecodeSql("trend", "f.trend_state")
--   regime_decode: fragment — labelDecodeSql("regime", "f.regime_state")
--   sec_type: value smallint — the sec_type's LABEL_CODE
--   code: value text or None — bound to one code
--   anchor_date: value date or None — bound to one anchor (None = latest per code)
--   identity_table: fragment — IDENTITY_TABLE[secType] (the sec_type's
--     stats identity source, scalar-subqueried for the display name)
--   watch_sec_type: value text — the request's sec_type TEXT ('index' /
--     'etf' / 'stock' / 'debt' — strategy.watch_list.sec_type is TEXT
--     while the stored column above is the SMALLINT label code)
--   watched_only: value bool or None — true = the Watch List Selected
--     mode: only the reader's ticked codes (strategy.watch_list) come
--     back; NULL/false = every code of the scope
SELECT f.anchor_date, f.code,
       EXISTS (SELECT 1 FROM strategy.watch_list wl
               WHERE wl.sec_type = {{watch_sec_type}}::text
                 AND wl.code = f.code) AS watched,
       (SELECT i.name FROM {{identity_table}} i
        WHERE i.code = f.code
        ORDER BY i.date DESC LIMIT 1) AS code_name,
       {{direction_decode}} AS direction,
       f.sigma_mult, f.trigger_no, f.base_close, f.sigma_20d_pct,
       f.forecast_close, f.forecast_change_pct,
       {{action_decode}} AS action,
       f.confidence,
       {{kernel_state_decode}} AS kernel_state,
       f.gate_score, f.hist_score, f.kernel_scale,
       f.signal_reason, f.model_config,
       {{signal_type_decode}} AS signal_type,
       {{sub_type_decode}} AS signal_sub_type,
       f.signal_value, f.signal_threshold, f.signal_excess_pct,
       f.confidence_bp, f.gate_weight, f.contribution,
       {{trend_decode}} AS trend_state,
       {{regime_decode}} AS regime_state,
       f.position_open, f.would_execute, f.strategy_name,
       f.updated_at
FROM strategy.forecast_next_day f
WHERE f.sec_type = {{sec_type}}
  AND ({{code}}::text IS NULL OR f.code = {{code}})
  AND (
      {{anchor_date}}::date IS NOT NULL
      OR f.anchor_date = (
          SELECT MAX(f2.anchor_date) FROM strategy.forecast_next_day f2
          WHERE f2.sec_type = f.sec_type AND f2.code = f.code
      )
  )
  AND ({{anchor_date}}::date IS NULL OR f.anchor_date = {{anchor_date}}::date)
  AND ({{watched_only}}::bool IS NOT TRUE
       OR EXISTS (SELECT 1 FROM strategy.watch_list wl
                  WHERE wl.sec_type = {{watch_sec_type}}::text
                    AND wl.code = f.code))
ORDER BY f.code, f.direction, f.sigma_mult, f.trigger_no
