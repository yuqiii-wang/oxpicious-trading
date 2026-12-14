-- ============================================================================
--  Debt Roof/Floor Trendlines — LEVEL ESTIMATES (压力支撑估计) — one row
--  per ChinaBond yield series per published session per window per
--  method: the estimated roof (resistance on the YIELD) / floor
--  (support) level AT `date` under one quantitative method, from the
--  strictly-causal rolling window ending there — the MA-Spread
--  estimates semantics (analysis.mov_ave_spreads_roof_floor_estimates)
--  on the yield-streaks registry. A YIELD has no intraday range, so
--  every estimate is a YIELD level (%).
--
--    Table: analysis.debt_roof_floor_estimates
--    PK: (curve, tenor, date, period, method) — unpartitioned
--    (43 series x ~250 sessions/year x 6 windows x 6 methods; the
--    debt-market card set precedent)
--
--  POPULATION
--    analysis.debt_analytics (Python module, steps/roof_floor.py — the
--    mov_ave_spread estimate kernel on the shared yield-series
--    registry). ALL INSERTs in Python. Point-in-time rows maintained
--    by missing date (the per-date debt-table writer path); --force
--    truncates + regenerates.
--
--  METHOD registry = the SHARED static.label_dim 'roof_floor_method'
--  SMALLINT codes (the same vocabulary analysis.mov_ave_spreads_roof_
--  floor_estimates stores; NO new domain):
--    0 trendline  the roof/floor anchor LINE (debt_roof_floor_lines
--                 semantics) extrapolated to `date`: 2nd anchor value +
--                 slope x sessions-since-it (per side; NULL when the
--                 anchors do not determine a line)
--    1 donchian   the window's max / min yield
--    2 quantile   the rolling 90th / 10th yield percentile
--    3 channel    the OLS fit of the yields on session position at
--                 `date` ± 2 x residual σ (NULL under 3 observations)
--    4 boll       SMA(period) ± 2 x population σ of the yield
--    5 median     the NaN-skipping median of methods 0-4 per (date,
--                 period) — the cross-method consensus (the UI
--                 default: on 2020-2026 trending yields the two-point
--                 trendline extrapolates far past its anchors and can
--                 cross its own floor, while the consensus brackets
--                 the yield on ~95% of rows —
--                 temp_scripts/debt_roof_floor_quality_study_2026-11-30.py)
--  is_recently_breached = TRUE when ALL of the last 5 published
--  sessions sat beyond the level AS IT STOOD 5 sessions earlier (the
--  fixed d-5 line; roof side above it / floor side below it).
--  ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Quantitative roof/floor LEVEL ESTIMATES of the ChinaBond yield series (treasury + credit) — per series per session per window per method (trendline / donchian / quantile / channel / boll / median, the shared roof_floor_method registry), the estimated resistance and support YIELD level at the session plus the recently-breached flag (all of the last 5 sessions beyond the d-5 line); the median consensus is the robust read on trending yields.
-- tags: debt, 债券, roof estimate, 压力位估计, floor estimate, 支撑位估计, est level, 估计位, donchian, bollinger, 布林, quantile, 分位, regression channel, 回归通道, median, 中位数, consensus, 一致, breach, 突破, method, 方法, yield, 收益率, cgb, 国债, credit curve, 信用债

CREATE TABLE IF NOT EXISTS analysis.debt_roof_floor_estimates (
    curve               TEXT          NOT NULL,  -- static.debt_classification.code ('cgb' + the 12 credit keys)
    tenor               SMALLINT      NOT NULL,  -- 'bond_tenor' label code (1y=17 .. 10y=26)
    date                DATE          NOT NULL,  -- the published interbank session
    period              INTEGER       NOT NULL,  -- the window in published sessions {60, 120, 252, 504, 756, 1260}
    method              SMALLINT      NOT NULL,  -- the 'roof_floor_method' label code (0 trendline .. 5 median)

    yield_pct           NUMERIC(8,4)  NOT NULL,  -- the yield (%) on date (the estimate reference)
    roof_estimate       NUMERIC(8,4),            -- the estimated resistance level on the YIELD at date
    floor_estimate      NUMERIC(8,4),            -- the estimated support level at date
    is_recently_breached BOOLEAN NOT NULL DEFAULT FALSE,  -- ALL of the last 5 sessions beyond the d-5 line

    CONSTRAINT pk_debt_roof_floor_estimates PRIMARY KEY (curve, tenor, date, period, method)
);

CREATE INDEX IF NOT EXISTS idx_debt_roof_floor_estimates_series
    ON analysis.debt_roof_floor_estimates (curve, tenor, date, period, method);

COMMENT ON TABLE  analysis.debt_roof_floor_estimates IS 'Quantitative roof/floor level estimates of the ChinaBond yield series (the short-term movements registry): per series per published session per window period in {60, 120, 252, 504, 756, 1260} per method, the estimated resistance (roof_estimate) / support (floor_estimate) YIELD level at `date` from the strictly-causal rolling window ending there, plus the recently-breached flag. method is its static.label_dim (''roof_floor_method'') SMALLINT code: 0 trendline (the anchor line of analysis.debt_roof_floor_lines extrapolated to `date`), 1 donchian (window max/min yield), 2 quantile (rolling 90th/10th percentile), 3 channel (OLS fit on session position at `date` ± 2 residual σ, ≥ 3 observations), 4 boll (SMA ± 2 population σ), 5 median (the NaN-skipping consensus of 0-4 — the UI default: on trending yields the two-point trendline extrapolates far past its anchors and can cross its own floor, the consensus brackets the yield on ~95% of rows). A yield has no intraday range — every level is a YIELD level (%). Point-in-time rows maintained by missing date. Built by analysis.debt_analytics; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.debt_roof_floor_estimates.curve            IS 'The yield series'' curve — static.debt_classification.code: ''cgb'' (treasury, stats.debt_treasury) or a ChinaBond credit-curve key (stats.debt_credit_curve via its classification row).';
COMMENT ON COLUMN analysis.debt_roof_floor_estimates.tenor            IS 'The series'' tenor — the ''bond_tenor'' label code (static.label_dim; ascending maturity 0..31 plus composite mean buckets 32 all / 33 short (<= 1y) / 34 long (> 1y)).';
COMMENT ON COLUMN analysis.debt_roof_floor_estimates.date             IS 'The published interbank session the estimate applies AT — every method reads only the window ending at this date (strictly causal).';
COMMENT ON COLUMN analysis.debt_roof_floor_estimates.period           IS 'The rolling window in published sessions: one of {60, 120, 252, 504, 756, 1260}.';
COMMENT ON COLUMN analysis.debt_roof_floor_estimates.method           IS 'The estimate method — its static.label_dim (''roof_floor_method'') SMALLINT code: 0=trendline, 1=donchian, 2=quantile, 3=channel, 4=boll, 5=median (the same codes analysis.mov_ave_spreads_roof_floor_estimates stores).';
COMMENT ON COLUMN analysis.debt_roof_floor_estimates.yield_pct        IS 'The yield (%) on date — the estimate reference.';
COMMENT ON COLUMN analysis.debt_roof_floor_estimates.roof_estimate    IS 'The estimated resistance level on the YIELD at date (%); NULL where the method has no level (e.g. trendline without both anchors, channel under 3 observations).';
COMMENT ON COLUMN analysis.debt_roof_floor_estimates.floor_estimate   IS 'The estimated support level at date (%).';
COMMENT ON COLUMN analysis.debt_roof_floor_estimates.is_recently_breached IS 'TRUE when ALL of the last 5 published sessions sat beyond the level AS IT STOOD 5 sessions earlier (the fixed d-5 line — roof side above it / floor side below it); FALSE otherwise (short history, NULL d-5 level, or any non-breach session). The UI draws a breached estimate faded — an overrun level de-emphasizes until it is a level again.';
