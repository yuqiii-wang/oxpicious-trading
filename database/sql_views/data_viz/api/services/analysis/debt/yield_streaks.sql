-- Debt analytics — every ChinaBond yield series' band-break excursion
-- streaks (analysis.debt_yield_streaks, built by the pipeline): the
-- episodes where a (curve, tenor) yield stayed above / below its own
-- month-anchored trailing percentile band. The SIDE is derived at
-- query time (never stored): the streak's end_value against its END
-- month's band legs — a streak never switches sides, so the end day's
-- own-month band decides exactly (the pe_pct_streaks derivation). The
-- whole history is served; the UI filters by series / window /
-- tightness client-side. Tenor decodes through the label index; the
-- curve's display name comes off its classification row.
-- Serves GET /api/analysis/debt/yield-streaks
-- args:
--   tenor_decode: fragment — labelDecodeSql("bond_tenor", "s.tenor")
    SELECT s.curve,
           k.name          AS curve_name,
           k.industry_label AS family,
           {{tenor_decode}} AS tenor,
           s.period,
           s.pct_type,
           CASE
             WHEN s.end_value > s.band_high THEN 'high'
             WHEN s.end_value < s.band_low  THEN 'low'
           END AS side,
           s.start_date,
           s.end_date,
           s.start_value,
           s.end_value,
           s.max_value,
           s.min_value,
           s.band_high,
           s.band_low,
           s.std_dev,
           s.day_count
    FROM analysis.debt_yield_streaks s
    JOIN static.debt_classification k ON k.code = s.curve
    ORDER BY s.curve, s.tenor, s.period, s.pct_type, s.start_date ASC
