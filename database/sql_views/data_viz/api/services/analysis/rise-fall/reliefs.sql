-- Rise/Fall Asymmetry — one security's relief moves inside legs in a
-- bounded window (analysis_composites.rise_fall_reliefs): the >=2%
-- moves against their leg, closed by a later new leg extreme (fall leg:
-- relief rallies — the chart's rebound markers; rise leg: pullbacks).
-- Serves GET /api/analysis/rise-fall/reliefs
-- args:
--   sec_type_code: value int — static.label_dim sec_type SMALLINT code
--   code: value text
--   date_from: value date — the window's first relief origin
    SELECT
        t.code,
        t.leg_start_date,
        t.side,
        {{side_decode}} AS side_label,
        t.start_date,
        t.end_date,
        t.size_pct,
        t.days,
        t.first_half
    FROM analysis_composites.rise_fall_reliefs t
    WHERE t.sec_type = {{sec_type_code}}
      AND t.code = {{code}}
      AND t.start_date >= {{date_from}}
    ORDER BY t.start_date ASC
