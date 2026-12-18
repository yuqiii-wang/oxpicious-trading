-- Rise/Fall Asymmetry — one security's zigzag legs in a bounded window
-- (analysis_composites.rise_fall_legs) with the per-leg speed + extent
-- measures. The provisional tail leg carries confirm_date NULL; the UI
-- renders it as the open leg.
-- Serves GET /api/analysis/rise-fall/legs
-- args:
--   sec_type_code: value int — static.label_dim sec_type SMALLINT code
--   code: value text
--   date_from: value date — the window's first leg start
--   side_decode: fragment — labelDecodeSql("rf_leg_side", "t.side")
    SELECT
        t.code,
        t.start_date,
        t.end_date,
        t.confirm_date,
        t.side,
        {{side_decode}} AS side_label,
        t.chg_pct,
        t.days,
        t.speed_bp,
        t.er,
        t.sigma_ext,
        t.tte,
        t.pivot_pos,
        t.relief_count,
        t.relief_total_pct,
        t.relief_max_pct,
        t.relief_med_days,
        t.relief_early_share,
        t.retracement_frac,
        t.mae_pct
    FROM analysis_composites.rise_fall_legs t
    WHERE t.sec_type = {{sec_type_code}}
      AND t.code = {{code}}
      AND t.start_date >= {{date_from}}
    ORDER BY t.start_date ASC
