-- ============================================================================
--  Risk PERFORMANCE — the DATED FORECASTS of the Signals Risks page's
--  rules at a MONTH-END STRIDE (the analysis_signals.valuation_performance
--  twin; ↔ analysis_signals.history_signal_performance: one run per
--  date, never purged). The page's PERFORMANCE HISTORY panel — BELOW the
--  chart — shows one date's run: the 1y / 2y / 3y / 5y highs and lows
--  ahead of it (the latest date's run by default).
--  Table: analysis_signals.risk_performance
--    PK: (code, sec_type, risk_type, risk_sub_type, target, horizon,
--         date)
--
--  THE RUN HISTORY IS A FORECAST MADE ON A HISTORY DATE: a RUN stands
--  on a date D and states the HIGH and the LOW each TARGET curve
--  reaches over the NEXT 1y / 2y / 3y / 5y rows after D — a change vs
--  the level AT D. Risk does not trigger buy/sell: the run only records
--  which SIDE was in force at D (the date's own trailing rank inside a
--  side's zone — the outer decile at the side's own end: 0 high (the
--  margin balance's leveraged reading; the roof/floor gap's
--  roof-pressed reading), 1 low (the deleveraged reading;
--  floor-tested)). No column of this table looks back.
--
--  date      each month's LAST row of the rule's curve (the month-end
--            stride), counted only once a later row exists (the
--            still-open newest month is not a month end until the next
--            month's first row lands). EVERY month end is a run.
--  horizon   the forecast horizons: horizon_rows 252 / 504 / 756 / 1260
--            rows = 1y / 2y / 3y / 5y (the repo's 252-rows-a-year
--            convention) — the window is the H GRID rows after D.
--  fwd_high / fwd_low   the max / the min of the TARGET's level over
--            the window, as a change vs the level AT D — EACH TARGET
--            in its own change unit: a % change of the level (the
--            balance level for the margin type, the price chain for
--            the underlying), a percentage-point move of the position
--            for the roof/floor gap's range-position curve (its
--            0..100% scale has no ratio % change). Realized in full
--            once the H rows have elapsed; LIVE (the extremes SO FAR)
--            while only part of the window exists.
--  fwd_high_rows / fwd_low_rows   SINCE THE MONTH END, HOW MANY ROWS
--            it took to reach those extremes over the window time:
--            the grid-row offset AFTER D at which the target FIRST
--            reaches fwd_high / fwd_low (the first occurrence — 1 = the
--            very next row after the date; ties keep the earliest).
--            NULL wherever the extreme itself is NULL.
--  fwd_rows  how many rows of the window exist at write time
--            (horizon_rows = complete; less = live).
--
--  EMPTY BELOW ONE MONTH: with fewer than 21 rows (252 / 12) after D
--  the forecast is left NULL — fwd_high / fwd_low NULL, fwd_rows = the
--  rows so far. The newest month end therefore reads EMPTY until a
--  month has passed.
--
--  THE TARGET DIM names the curve the extremes are measured on:
--
--    target 0 curve       the rule's own risk curve (the balance level
--                         column of analysis_signals.risk) — the margin
--                         balance level has NO benchmark, the extreme
--                         is a % change of the level vs the date.
--    target 1 underlying  the security's UNDERLYING movement curve, NO
--                         benchmark — never the balance itself: the raw
--                         close level (index / industry composite), or
--                         the chain of the source-published daily
--                         changes (etf / stock — split- and
--                         dividend-robust); the extreme is a % change
--                         vs the date. THE RISK QUESTION this target
--                         answers: when the leverage sits in its high
--                         or low zone, how far does
--                         the PRICE move over the next horizons. The
--                         month-end dates are ALWAYS the rule's own
--                         curve's — the underlying is aligned onto the
--                         curve's row grid by date and rides that grid
--                         (a grid date the underlying lacks reads null
--                         there; an all-null window stays NULL).
--
--  Row grain: one row per (code, sec_type, risk_type, risk_sub_type,
--  target, horizon, date) — every month end of a curve carries all its
--  horizons on both targets. A young curve with no completed month yet
--  (no month followed by a later row) has no run.
--
--  NO MEASURED NUMBERS YET: the margin curves' history (the margin
--  lists' own publication history) is younger and thinner than the PE
--  curves' — the rule document's note states the measure extends as
--  the history grows; nothing is dressed.
--
--  DETERMINISM: the extremes are exact order statistics, and each
--  extreme's first-arrival offset is exact too — a re-run of an
--  unchanged curve rewrites the same values (the history does not
--  drift).
--
--  POPULATION: analysis.analysis_signals.risks (Python module; all
--  INSERTs in Python per project rule) — its evaluation step, every
--  run: every month end of every in-scope security is re-measured and
--  upserted in place (past runs are the point of the table and are
--  never purged; --force purges the scope's rows before the rewrite).
--  A curve's run set is a PURE FUNCTION OF ITS CURVE: a stored date
--  that is no longer a month end of it (a backfilled month-end hole
--  moved the month end) loses its rows on the next run.
--
--  sec_type: static.label_dim 'sec_type' (0 etf / 1 index / 2 stock /
--  3 industry).
--  risk_type / risk_sub_type: the rule's key (the static.label_dim
--  domains of analysis_signals.risk_rules).
-- ============================================================================

-- ----------------------------------------------------------------------------
--  Table: analysis_signals.risk_performance  (the dated forecast runs)
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each security's risk-rule forecast history at a month-end stride — standing on each month end, how high and how low a target curve went over the next one, two, three and five years, and how many rows into each window it took to reach those highs and lows: the rule's own risk curve (the margin balance level for the margin type, the roof/floor range position for the roof-floor-gap type) and, as a second dimension, the security's underlying movement curve (the price chain — no benchmark); each dated run also records which side (high / low — the generic positional pair; the margin reading: the HIGH end is the leveraged side, the gap reading: roof-pressed / floor-tested) was in force on its date.
-- tags: risk, 风险, performance, 绩效, performance history, 绩效历史, forecast, 预测, forecast from date, 从日期预测, future highs and lows, 未来高低点, high, 高点, low, 低点, days to extreme, 到达极值天数, horizon, 周期, leveraged, 杠杆化, deleveraged, 去杠杆, side, 方向, month end, 月末, margin, 融资, margin balance, 融资余额, roof floor gap, 顶底缺口, range position, 区间位置, roof-pressed, 顶位, floor-tested, 底位, underlying, 标的, underlying curve, 标的曲线, price chain, 价格链

CREATE TABLE IF NOT EXISTS analysis_signals.risk_performance (
    sec_type            SMALLINT  NOT NULL,  -- label code (static.label_dim 'sec_type')
    code                TEXT      NOT NULL,  -- the security (exact analysis_signals.risk key)
    risk_type           SMALLINT  NOT NULL,  -- label code (static.label_dim 'risk_type')
    risk_sub_type       SMALLINT  NOT NULL,  -- label code (static.label_dim 'risk_sub_type')
    target              SMALLINT  NOT NULL,  -- label code (static.label_dim 'risk_target')
    date                DATE      NOT NULL,  -- the run's date: a MONTH END of the curve
    horizon             SMALLINT  NOT NULL,  -- label code (static.label_dim 'risk_horizon')
    side                SMALLINT,            -- label code (static.label_dim 'risk_side'); NULL = neither side in force

    horizon_rows    SMALLINT  NOT NULL,  -- the horizon in rows (252 / 504 / 756 / 1260)

    -- THE FORECAST from the run's date: the high / low the target curve
    -- reaches over the NEXT horizon rows after the date, vs the level at
    -- the date — realized in full once the horizon has elapsed, the
    -- extremes SO FAR (live) while it has not; NULL below one month
    fwd_high        DOUBLE PRECISION,
    fwd_low         DOUBLE PRECISION,
    -- HOW MANY ROWS after the date it took to reach each extreme (the
    -- first occurrence — 1 = the very next row; ties keep the earliest);
    -- NULL wherever the extreme itself is NULL
    fwd_high_rows   INTEGER,
    fwd_low_rows    INTEGER,
    fwd_rows        INTEGER   NOT NULL,  -- rows of the window that exist (< horizon_rows = live)

    -- the forecast definition in force, captured with the run
    rule_params      JSONB     NOT NULL,
    created_at       TIMESTAMP NOT NULL DEFAULT now(),

    CONSTRAINT pk_risk_performance PRIMARY KEY (
        code, sec_type, risk_type, risk_sub_type, target,
        horizon, date)
);

CREATE INDEX IF NOT EXISTS idx_risk_performance_sec_type_date
    ON analysis_signals.risk_performance (sec_type, risk_type, date);

COMMENT ON TABLE  analysis_signals.risk_performance IS 'The DATED FORECAST history of the Analysis Signals Risks page''s rules at a month-end stride (2026-12-08, the analysis_signals.valuation_performance twin). A RUN stands on a date D — each month''s last row of the rule''s curve — and states the HIGH and the LOW each TARGET curve reaches over the NEXT 1y / 2y / 3y / 5y rows after D, as a change vs the level AT D (EACH TARGET in the rule''s own change unit: a % change for the margin balance and the underlying price, a percentage-point move of the position for the roof/floor gap''s range-position curve). Risk does not trigger buy/sell: the run only records which SIDE was in force at D (side = the date''s own trailing rank inside a side''s zone — the outer decile at the side''s own end: 0 high (the margin balance''s leveraged reading; the gap rule''s roof-pressed reading), 1 low (the deleveraged reading; the gap rule''s floor-tested reading); NULL = neither). TARGET 0 curve = the rule''s own risk curve (no benchmark). TARGET 1 underlying = the security''s UNDERLYING movement curve, no benchmark — the raw close level (index / industry composite) or the chain of the source-published daily changes (etf / stock, split- and dividend-robust) as a % change; never the risk level itself; it rides the curve''s row grid. Realized in full once the horizon''s rows have elapsed (fwd_rows = horizon_rows); LIVE — the extremes so far — while only part of the window exists (fwd_rows < horizon_rows); EMPTY below one month (fewer than 21 rows after D leave fwd_high / fwd_low NULL, fwd_rows = the rows so far). Every month end is a run (the still-open newest month is not a month end yet). Each extreme also carries its FIRST-ARRIVAL OFFSET (fwd_high_rows / fwd_low_rows: the grid-row offset after D at which the target first reached the extreme, NULL with the extreme). Written by analysis.analysis_signals.risks''s evaluation step every run — every month end of each in-scope security re-measured and upserted in place, bit-stable across runs; past runs are the point of the table and are never purged.';
COMMENT ON COLUMN analysis_signals.risk_performance.sec_type            IS 'Security type as its static.label_dim (''sec_type'' domain) SMALLINT code: 0 = etf, 1 = index, 2 = stock, 3 = industry.';
COMMENT ON COLUMN analysis_signals.risk_performance.code                IS 'The security''s code (exact analysis_signals.risk key; stock codes keep their exchange suffix).';
COMMENT ON COLUMN analysis_signals.risk_performance.risk_type           IS 'The RISK TYPE as its static.label_dim (''risk_type'' domain) SMALLINT code of the rule the run forecasts for: 0 = margin (the industry scope''s per-member-normalized balance curve), 1 = roof_floor_gap (the etf / index / stock / industry scopes).';
COMMENT ON COLUMN analysis_signals.risk_performance.risk_sub_type       IS 'The RISK SUB TYPE as its static.label_dim (''risk_sub_type'' domain) SMALLINT code of the rule the run forecasts for: 0 = balance (the margin type''s curve), 6..9 = range_position_60d..range_position_504d (the roof_floor_gap type''s position day-range curves — the 2026-12-13 split; the single-window range_position = code 1 retired), 2..5 = slope_60d..slope_504d (the roof_floor_gap type''s signed slope day-range gauges, 2026-12-12 — the pace off the active extreme, percent per session).';
COMMENT ON COLUMN analysis_signals.risk_performance.target              IS 'WHICH CURVE the forecast high / low are measured on, as its static.label_dim (''risk_target'' domain) SMALLINT code: 0 = curve (the rule''s own risk curve — the margin balance level, the roof/floor range position), 1 = underlying (the security''s UNDERLYING movement curve, no benchmark — the raw close level or the source daily-change chain; never the risk level itself). The run''s dates are always the rule''s own curve''s month ends.';
COMMENT ON COLUMN analysis_signals.risk_performance.date                IS 'The RUN''s date — a MONTH END of the rule''s curve: each month''s last row (a month counts once a later row exists; the still-open newest month is not a month end yet). The run forecasts forward FROM this date. A re-run upserts the same date''s rows in place (the live windows grow); past runs are never purged.';
COMMENT ON COLUMN analysis_signals.risk_performance.horizon             IS 'The FORECAST HORIZON as its static.label_dim (''risk_horizon'' domain) SMALLINT code: 0 = 1y, 1 = 2y, 2 = 3y, 3 = 5y (the horizon in rows is horizon_rows).';
COMMENT ON COLUMN analysis_signals.risk_performance.side                IS 'The RISK SIDE in force on the run''s date, as its static.label_dim (''risk_side'' domain) SMALLINT code — whether the date''s own trailing rank sits in a side''s zone (the outer zone_frac of the own-history rank at that side''s own end: 0 high = the HIGH end''s top band (the margin balance''s leveraged reading; the gap rule''s roof-pressed reading), 1 low = the LOW end''s bottom band (the deleveraged reading; the gap rule''s floor-tested reading)); NULL = neither side in force (or the rank still inside its warm-up). A side is a reading recorded with the run, never a trigger — the forecast is one value per date x target x horizon, not per side.';
COMMENT ON COLUMN analysis_signals.risk_performance.horizon_rows        IS 'The forecast horizon in rows (252 / 504 / 756 / 1260 = 1y / 2y / 3y / 5y): the forward window is the curve''s H grid rows AFTER the run''s date.';
COMMENT ON COLUMN analysis_signals.risk_performance.fwd_high            IS 'THE FORECAST: the highest level of the TARGET curve over the NEXT horizon rows AFTER the run''s date, as a change vs the level AT the date in the rule''s own change unit (a % change of the level for the margin balance and the underlying price; a percentage-point move for the roof/floor gap''s range position). Realized once the horizon has elapsed; the extreme SO FAR while the window is partly in the future (fwd_rows < horizon_rows). NULL when fewer than 21 rows (one month) follow the date, when no usable level follows on the target, or when the level at the date itself is missing.';
COMMENT ON COLUMN analysis_signals.risk_performance.fwd_low             IS 'The lowest level of the TARGET curve over the NEXT horizon rows after the run''s date (same units and the same NULL rules as fwd_high).';
COMMENT ON COLUMN analysis_signals.risk_performance.fwd_high_rows       IS 'SINCE THE MONTH END, HOW MANY ROWS it took to reach the high over the window time: the grid-row offset AFTER the run''s date at which the TARGET curve FIRST reaches fwd_high — the first occurrence (ties keep the earliest; 1 = the very next row after the date; the curve''s own row grid, 252 rows = 1y). On a live window the offset is within the rows so far and can still move as rows arrive. NULL wherever fwd_high itself is NULL.';
COMMENT ON COLUMN analysis_signals.risk_performance.fwd_low_rows        IS 'The grid-row offset AFTER the run''s date at which the TARGET curve FIRST reaches fwd_low (the same definition as fwd_high_rows, for the low; NULL with fwd_low).';
COMMENT ON COLUMN analysis_signals.risk_performance.fwd_rows            IS 'How many rows of the forward window exist at write time: horizon_rows once the horizon has fully elapsed (the forecast is complete); less for the newest month ends — their fwd_high / fwd_low are the live extremes so far, or NULL below 21 rows.';
COMMENT ON COLUMN analysis_signals.risk_performance.rule_params         IS 'The forecast definition in force when the run was written (the target this row measures, its benchmark mode, the change unit, the month-end stride, the horizons in rows, the zone edge, the one-month minimum rows and the leveraged end).';
