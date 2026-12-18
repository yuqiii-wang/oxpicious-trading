-- The run's codes' LATEST registered forecast anchors — the pipeline's
-- INCREMENTAL input: a code whose registered anchor already IS its
-- current anchor AND whose decision was made under its current model
-- config is skipped (ForecastService._is_current); --force purges the
-- scope and regenerates instead. The latest anchor is read off the
-- DECISION rows (trigger_no 0) — the row that carries the model config
-- the decision was made under (NULL on a row of the retired rule-cell
-- logic: such a code re-forecasts). Reads filter on the table's primary
-- key columns (anchor_date, sec_type, code, ...).
-- args:
--   sec_type: value smallint — the sec_type's SEC_TYPE_CODE
--   codes: value text[] — the run's codes
SELECT DISTINCT ON (f.code)
       f.code, f.anchor_date, f.model_config
FROM strategy.forecast_next_day f
WHERE f.sec_type = {{sec_type}} AND f.code = ANY({{codes}})
  AND f.trigger_no = 0
ORDER BY f.code, f.anchor_date DESC, f.direction, f.sigma_mult
