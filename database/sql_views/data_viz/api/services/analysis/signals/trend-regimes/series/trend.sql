-- Trends & Regimes day series — the TREND rule's underlying: one
-- security's per-date price-trend states off analysis.trend_days (the
-- store analysis.analysis_signals fills through analysis.trends.
-- trend_state.attach_trend — IMPORTED verbatim, never recomputed). The
-- trend SMALLINT code decodes through static.label_dim 'trend' at this
-- boundary (labels never ride the pipeline frames). The store carries the
-- state alone — no companion evidence columns.
-- Serves GET /api/analysis/signals/trend-regimes/series (the trend sub type)
-- args:
--   sec_type:     value smallint — static.label_dim 'sec_type' code
--   codes:        value text[] — the security's STORED code forms (a
--                 stock's bare pick = its suffix variants; etf / index
--                 keys are one form)
--   trend_decode: fragment — labelDecodeSql("trend", "t.trend")
    SELECT t.date,
           t.trend,
           {{trend_decode}} AS trend_label
    FROM analysis.trend_days t
    WHERE t.sec_type = {{sec_type}}::smallint
      AND t.code = ANY({{codes}}::text[])
    ORDER BY t.date
