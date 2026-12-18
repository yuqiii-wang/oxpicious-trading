-- The Strategy → Forecast page read for sec_type='debt' (sec_type=4):
-- strategy.forecast_next_day rows decoded through static.label_dim, with
-- display names composed from static.debt_classification + tenor suffix.
-- Row grain: trigger_no 0 = the scenario's DECISION row (the singleton
-- debt portfolio's verdict under the yield scenario + its model config),
-- 1..n = one constituent Roof/Floor rule event each (strategy/forecast/
-- forecast.sql documents the columns). Serves
-- GET /api/strategy/forecast?sec_type=debt.
-- args:
--   direction_decode: fragment — labelDecodeSql("forecast_direction", "f.direction")
--   signal_type_decode: fragment — labelDecodeSql("signal_type", "f.signal_type")
--   sub_type_decode: fragment — labelDecodeSql("signal_sub_type", "f.signal_sub_type")
--   action_decode: fragment — labelDecodeSql("action", "f.action")
--   kernel_state_decode: fragment — labelDecodeSql("kernel_state", "f.kernel_state")
--   trend_decode: fragment — labelDecodeSql("trend", "f.trend_state")
--   regime_decode: fragment — labelDecodeSql("regime", "f.regime_state")
--   sec_type: value smallint — LABEL_CODE.sec_type.debt (4)
--   code: value text or None — bound to one '<curve>_<tenor>' code
--   anchor_date: value date or None — bound to one anchor (None = latest per code)
--   watch_sec_type: value text — 'debt' (strategy.watch_list.sec_type is
--     TEXT while the stored column above is the SMALLINT label code)
--   watched_only: value bool or None — true = the Watch List Selected
--     mode: only the reader's ticked curve codes (strategy.watch_list)
--     come back; NULL/false = every code of the scope
    SELECT f.anchor_date,
           f.code,
           EXISTS (SELECT 1 FROM strategy.watch_list wl
                   WHERE wl.sec_type = {{watch_sec_type}}::text
                     AND wl.code = f.code) AS watched,
           COALESCE(dc.name, regexp_replace(f.code, '_[^_]+$', ''))
             || ' ' || substring(f.code from '[^_]+$') AS code_name,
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
    LEFT JOIN static.debt_classification dc
      ON dc.code = regexp_replace(f.code, '_[^_]+$', '')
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
