-- Rise/Fall Asymmetry — the cross-code snapshot: each code's LATEST
-- gauge row of the sec_type (DISTINCT ON code by date DESC), paginated
-- server-side (the row-scan list; new-feature-dev 20/page rule — the
-- page bound lives in this query, not the service). The name rides the
-- classification row; the state codes decode through the label index.
-- Serves GET /api/analysis/rise-fall/codes
-- args:
--   sec_type_code: value int — static.label_dim sec_type SMALLINT code
--   sec_type_text: value text — the classification row's type
--                                  ('index' / 'etf' / 'stock')
--   limit: value int — the page size
--   offset: value int — (page - 1) * page size
--   speed_state_decode: fragment — labelDecodeSql("rf_speed_state",
--                                                  "l.speed_state")
--   relief_state_decode: fragment — labelDecodeSql("rf_relief_state",
--                                                   "l.relief_state")
    WITH latest AS (
        SELECT DISTINCT ON (t.code)
            t.code,
            t.date,
            t.n_rows,
            t.n_rise_legs,
            t.n_fall_legs,
            t.speed_ratio,
            t.dur_ratio,
            t.relief_rate,
            t.retracement_frac,
            t.relief_early_share,
            t.updown_ratio,
            t.up_day_share,
            t.var_up_share,
            t.skew,
            t.gap_ratio,
            t.gap_up_bp,
            t.gap_dn_bp,
            t.jump_ratio,
            t.speed_ratio_pct_rank,
            t.gap_ratio_pct_rank,
            t.speed_state,
            t.relief_state
        FROM analysis_composites.rise_fall_daily t
        WHERE t.sec_type = {{sec_type_code}}
        ORDER BY t.code, t.date DESC
    ),
    total AS (
        SELECT count(*) AS n FROM latest
    )
    SELECT
        l.*,
        (SELECT n FROM total) AS total_rows,
        c.name AS sec_name,
        {{speed_state_decode}} AS speed_state_label,
        {{relief_state_decode}} AS relief_state_label
    FROM latest l
    LEFT JOIN stats.sec_classification c
           ON c.code = l.code
          AND c.type = {{sec_type_text}}::text
    ORDER BY l.code ASC
    LIMIT {{limit}} OFFSET {{offset}}
