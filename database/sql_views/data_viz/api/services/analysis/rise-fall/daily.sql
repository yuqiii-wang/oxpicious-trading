-- Rise/Fall Asymmetry — one security's per-day trailing-window SPEED +
-- EXTENT gauges (analysis_composites.rise_fall_daily). The state codes
-- decode through the label index beside the raw codes.
-- Serves GET /api/analysis/rise-fall/daily
-- args:
--   sec_type_code: value int — static.label_dim sec_type SMALLINT code
--   code: value text
--   date_from: value date — the window's first row
--   speed_state_decode: fragment — labelDecodeSql("rf_speed_state",
--                                                  "t.speed_state")
--   relief_state_decode: fragment — labelDecodeSql("rf_relief_state",
--                                                   "t.relief_state")
    SELECT
        t.code,
        t.date,
        t.n_rows,
        t.n_rise_legs,
        t.n_fall_legs,
        t.speed_ratio,
        t.dur_ratio,
        t.med_rise_speed_bp,
        t.med_fall_speed_bp,
        t.med_rise_days,
        t.med_fall_days,
        t.er_rise,
        t.er_fall,
        t.er_ratio,
        t.sigma_speed_ratio,
        t.tte_rise,
        t.tte_fall,
        t.amp_ratio,
        t.sigma_extent_ratio,
        t.pivot_pos_rise,
        t.pivot_pos_fall,
        t.recovery_ratio,
        t.retrace_ratio,
        t.med_mae_rise,
        t.med_mae_fall,
        t.dwell_high_60,
        t.dwell_low_60,
        t.dwell_high_252,
        t.dwell_low_252,
        t.days_since_high_60,
        t.days_since_low_60,
        t.relief_rate,
        t.retracement_frac,
        t.relief_early_share,
        t.speed_ratio_pct_rank,
        t.dur_ratio_pct_rank,
        t.er_ratio_pct_rank,
        t.sigma_speed_ratio_pct_rank,
        t.amp_ratio_pct_rank,
        t.sigma_extent_ratio_pct_rank,
        t.pivot_pos_fall_pct_rank,
        t.dwell_low_60_pct_rank,
        t.recovery_ratio_pct_rank,
        t.speed_state,
        {{speed_state_decode}} AS speed_state_label,
        t.relief_state,
        {{relief_state_decode}} AS relief_state_label
    FROM analysis_composites.rise_fall_daily t
    WHERE t.sec_type = {{sec_type_code}}
      AND t.code = {{code}}
      AND t.date >= {{date_from}}
    ORDER BY t.date ASC
