-- The Strategy → Forecast page read for sec_type='debt' (sec_type=4):
-- strategy.forecast_next_day rows decoded through static.label_dim, with
-- display names composed from static.debt_classification + tenor suffix.
-- Serves GET /api/strategy/forecast?sec_type=debt.
-- args:
--   direction_decode: fragment — labelDecodeSql("forecast_direction", "f.direction")
--   signal_type_decode: fragment — labelDecodeSql("signal_type", "f.signal_type")
--   sub_type_decode: fragment — labelDecodeSql("signal_sub_type", "f.signal_sub_type")
--   action_decode: fragment — labelDecodeSql("action", "f.action")
--   trend_decode: fragment — labelDecodeSql("trend", "f.trend_state")
--   regime_decode: fragment — labelDecodeSql("regime", "f.regime_state")
--   sec_type: value smallint — LABEL_CODE.sec_type.debt (4)
--   code: value text or None — bound to one '<curve>_<tenor>' code
--   anchor_date: value date or None — bound to one anchor (None = latest per code)
    SELECT f.anchor_date,
           f.code,
           COALESCE(dc.name, regexp_replace(f.code, '_[^_]+$', ''))
             || ' ' || substring(f.code from '[^_]+$') AS code_name,
           {{direction_decode}} AS direction,
           f.sigma_mult, f.trigger_no, f.base_close, f.sigma_20d_pct,
           f.forecast_close, f.forecast_change_pct,
           {{signal_type_decode}} AS signal_type,
           {{sub_type_decode}} AS signal_sub_type,
           {{action_decode}} AS action,
           f.signal_value, f.signal_threshold, f.signal_excess_pct,
           f.confidence_bp,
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
    ORDER BY f.code, f.direction, f.sigma_mult, f.trigger_no
