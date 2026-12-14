-- The hedge_pairs DEBT mode's yield-RSI DETERMINATION gauges — READ
-- from the analysis.debt_roof_floor_lines lattice (2026-12-02,
-- user-directed "debt signal should check from analysis debt data
-- rather than ad-hoc computation from somewhere else"): debt_analytics
-- owns the Wilder-RSI kernel + the shifted rank bars / recently-high /
-- low states / entry edges (windows 30 primary / 25 secondary, tails
-- 2/5 both sides; rsi6 is stored too — the overlay's third window).
-- One row per (curve, tenor, date): the lines carry PERIOD-INVARIANT
-- rule columns repeated across the six window rows, so MAX() over the
-- period rows aggregates them (the data_viz roof_floor_lines view's
-- pattern). The nightlies order debt_analytics (analysis_daily step 9)
-- BEFORE analysis_signals (step 10), so the lattice is current when
-- the debt rules read it.
--   curve + tenor (the 'bond_tenor' label code) key the series — the
--   fetch maps them onto the leg code '<curve>_<tenor-token>'.
        SELECT curve,
               tenor,
               extract(epoch from date)::float8 AS date,
               MAX(yrsi_30)::float8 AS yrsi_30,
               MAX(yrsi_bar_h2_30)::float8 AS yrsi_bar_h2_30,
               MAX(yrsi_bar_l2_30)::float8 AS yrsi_bar_l2_30,
               MAX(recent_high2_30)::smallint AS recent_high2_30,
               MAX(recent_low2_30)::smallint AS recent_low2_30,
               MAX(recent_high_ent2_30)::smallint AS recent_high_ent2_30,
               MAX(recent_low_ent2_30)::smallint AS recent_low_ent2_30,
               MAX(yrsi_bar_h5_30)::float8 AS yrsi_bar_h5_30,
               MAX(yrsi_bar_l5_30)::float8 AS yrsi_bar_l5_30,
               MAX(recent_high5_30)::smallint AS recent_high5_30,
               MAX(recent_low5_30)::smallint AS recent_low5_30,
               MAX(recent_high_ent5_30)::smallint AS recent_high_ent5_30,
               MAX(recent_low_ent5_30)::smallint AS recent_low_ent5_30,
               MAX(yrsi_25)::float8 AS yrsi_25,
               MAX(yrsi_bar_h2_25)::float8 AS yrsi_bar_h2_25,
               MAX(yrsi_bar_l2_25)::float8 AS yrsi_bar_l2_25,
               MAX(recent_high2_25)::smallint AS recent_high2_25,
               MAX(recent_low2_25)::smallint AS recent_low2_25,
               MAX(recent_high_ent2_25)::smallint AS recent_high_ent2_25,
               MAX(recent_low_ent2_25)::smallint AS recent_low_ent2_25,
               MAX(yrsi_bar_h5_25)::float8 AS yrsi_bar_h5_25,
               MAX(yrsi_bar_l5_25)::float8 AS yrsi_bar_l5_25,
               MAX(recent_high5_25)::smallint AS recent_high5_25,
               MAX(recent_low5_25)::smallint AS recent_low5_25,
               MAX(recent_high_ent5_25)::smallint AS recent_high_ent5_25,
               MAX(recent_low_ent5_25)::smallint AS recent_low_ent5_25,
               MAX(yrsi_6)::float8 AS yrsi_6,
               MAX(yrsi_bar_h2_6)::float8 AS yrsi_bar_h2_6,
               MAX(yrsi_bar_l2_6)::float8 AS yrsi_bar_l2_6,
               MAX(recent_high2_6)::smallint AS recent_high2_6,
               MAX(recent_low2_6)::smallint AS recent_low2_6,
               MAX(recent_high_ent2_6)::smallint AS recent_high_ent2_6,
               MAX(recent_low_ent2_6)::smallint AS recent_low_ent2_6,
               MAX(yrsi_bar_h5_6)::float8 AS yrsi_bar_h5_6,
               MAX(yrsi_bar_l5_6)::float8 AS yrsi_bar_l5_6,
               MAX(recent_high5_6)::smallint AS recent_high5_6,
               MAX(recent_low5_6)::smallint AS recent_low5_6,
               MAX(recent_high_ent5_6)::smallint AS recent_high_ent5_6,
               MAX(recent_low_ent5_6)::smallint AS recent_low_ent5_6
        FROM analysis.debt_roof_floor_lines
        GROUP BY curve, tenor, date
        ORDER BY curve, tenor, date ASC