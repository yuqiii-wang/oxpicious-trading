-- ============================================================================
--  Valuation PERFORMANCE — the DATED FORECASTS of the Signals Valuation
--  page's rules at a MONTH-END STRIDE (↔ analysis_signals.history_
--  signal_performance: one run per date, never purged). The page's
--  PERFORMANCE HISTORY panel — BELOW the chart — shows one date's run:
--  the 1y / 2y / 3y / 5y highs and lows ahead of it (the latest date's
--  run by default).
--  Table: analysis_signals.valuation_performance
--    PK: (code, sec_type, valuation_type, valuation_sub_type, target,
--         horizon, date)
--
--  THE RUN HISTORY IS A FORECAST MADE ON A HISTORY DATE (2026-12-07,
--  user-directed "the history run is for on a history date to do
--  forecast" / "remove legacy lookback implementation"): a RUN stands on
--  a date D and states the HIGH and the LOW each TARGET curve reaches
--  over the NEXT 1y / 2y / 3y / 5y rows after D — a change vs the level
--  AT D. Valuation does not trigger buy/sell: the run only records which
--  SIDE was in force at D (the date's own trailing rank inside a side's
--  zone). The earlier zone-entry statistics (the matured entries' count
--  / mean / median / quartiles per side — a look back at the curve's own
--  past) were REMOVED the same day: no column of this table looks back.
--
--  date      each month's LAST row of the rule's curve (the month-end
--            stride, user-directed "do evaluation with a stride of month
--            end"), counted only once a later row exists (the still-open
--            newest month is not a month end until the next month's
--            first row lands). EVERY month end is a run.
--  horizon   the forecast horizons: horizon_rows 252 / 504 / 756 / 1260
--            rows = 1y / 2y / 3y / 5y (the repo's 252-rows-a-year
--            convention) — the window is the H GRID rows after D.
--  fwd_high / fwd_low   the max / the min of the TARGET's level over
--            the window, as a change vs the level AT D — a % change of
--            the level for a ratio curve / a price chain (pct), a bp
--            change for a spread / a raw yield / a premium curve (bp).
--            EACH TARGET in its own change unit (the rule document's
--            curve change_unit vs its underlying spec's — the
--            2026-12-07 equity-bond premium is the first bp-curve /
--            pct-underlying combination). Realized in full
--            once the H rows have elapsed; LIVE (the extremes SO FAR)
--            while only part of the window exists.
--  fwd_high_rows / fwd_low_rows   SINCE THE MONTH END, HOW MANY ROWS
--            it took to reach those extremes over the window time
--            (2026-12-07, user-directed "split the window to show since
--            monthly end, how many days to pass to reach max/min over
--            the window time"): the grid-row offset AFTER D at which the
--            target FIRST reaches fwd_high / fwd_low (the first
--            occurrence — 1 = the very next row after the date; ties
--            keep the earliest). NULL wherever the extreme itself is
--            NULL (an empty forecast, or no usable row follows on the
--            target).
--  fwd_rows  how many rows of the window exist at write time
--            (horizon_rows = complete; less = live).
--
--  EMPTY BELOW ONE MONTH (user-directed "ok to set empty if less than
--  one month"): with fewer than 21 rows (252 / 12) after D the forecast
--  is left NULL — fwd_high / fwd_low NULL, fwd_rows = the rows so far.
--  The newest month end therefore reads EMPTY until a month has passed.
--
--  THE TARGET DIM names the curve the extremes are measured on
--  (2026-12-07, user-directed "add another dim for underlying curve not
--  pe no benchmark the curve 1,2,3,5 year highs and lows"; 2026-12-06
--  "just evaluate the curve highs/lows even if it is based on benchmark
--  offset, rather than src underlying movement curves"):
--
--    target 0 curve       the rule's own valuation curve (the level
--                         column of analysis_signals.valuation), in its two
--                         modes measured ALIKE:
--                           no benchmark      — the PE level (equity
--                                               scopes); the extreme is
--                                               a % change of the level
--                                               vs the date
--                                               (rule_params change_unit
--                                               'pct').
--                           benchmark offset  — a spread curve that
--                                               already carries its
--                                               benchmark: credit yield
--                                               minus same-tenor treasury
--                                               (spread_treasury), yield
--                                               minus the OMO policy
--                                               rate (spread_policy);
--                                               the extreme is a bp
--                                               change vs the date
--                                               (change_unit 'bp').
--    target 1 underlying  the security's UNDERLYING movement curve, NO
--                         benchmark — never the PE itself, and on debt
--                         the offset is never re-applied:
--                           equity  the security's own movement curve —
--                                   the raw close level (index /
--                                   industry composite), or the chain
--                                   of the source-published daily
--                                   changes (etf / stock — split- and
--                                   dividend-robust); the extreme is a
--                                   % change vs the date.
--                           debt    the series' RAW yield (the curve
--                                   the spread was offset FROM —
--                                   credit yield, the treasury curve's
--                                   own yield on cgb), in bp; the
--                                   extreme is a bp change vs the date.
--                         The month-end dates are ALWAYS the rule's own
--                         curve's — the underlying is aligned onto the
--                         curve's row grid by date and rides that grid
--                         (a grid date the underlying lacks reads null
--                         there; an all-null window stays NULL).
--
--  Row grain: one row per (code, sec_type, valuation_type,
--  valuation_sub_type, target, horizon, date) — every month end of a
--  curve carries all its horizons on both targets. A young curve with
--  no completed month yet (no month followed by a later row) has no
--  run.
--
--  WHAT THE 2026-12-06 STUDY MEASURED on the curve itself (each
--  security's own history at the outer 10% zones; the share of
--  securities where the cheap side's forward high beat the expensive
--  side's / the expensive side's forward low sat below the cheap side's):
--  PE — index 64% / 56% at 1y, 79% / 80% at 2y, 93% / 100% at 3y,
--  95% / 100% at 5y (stock 80% / 87% at 1y rising to 98% / 100% at 5y;
--  ETF 80% / 68% to 100% / 100%; industry 63% / 60% to 95% / 100%) — the
--  two sides overlap at 1y and separate as the horizon grows; the credit
--  spreads mean-revert from 1y (the cheap / wide side's forward low
--  deeper in ~90-100% of series, the tight side's forward high higher in
--  100%). The rule document's `measured` note carries these numbers; the
--  dated runs are the record to read them against.
--
--  DEPTH: equity PE history starts 2020-01 (a few ETF rows earlier), so
--  a 5y window completes only for dates up to about 2021-12 — the
--  newest dates' long horizons are live.
--
--  DETERMINISM: the extremes are exact order statistics, and each
--  extreme's first-arrival offset (fwd_high_rows / fwd_low_rows) is
--  exact too — a re-run of an unchanged curve rewrites the same values
--  (the history does not drift).
--
--  POPULATION: analysis.analysis_signals.valuation (Python module; all INSERTs in Python
--  per project rule) — its evaluation step, every run: every month end
--  of every in-scope security is re-measured and upserted in place
--  (past runs are the point of the table and are never purged; --force
--  purges the scope's rows before the rewrite). A curve's run set is a
--  PURE FUNCTION OF ITS CURVE: a stored date that is no longer a month
--  end of it (a backfilled month-end hole moved the month end — e.g.
--  the ETF curves' 2026-11-30 hole) loses its rows on the next run.
--
--  sec_type: static.label_dim 'sec_type' (0 etf / 1 index / 2 stock /
--  3 industry / 4 debt — the debt code is a '<curve>_<tenor>' series).
--  valuation_type / valuation_sub_type: the rule's key (the
--  static.label_dim domains of analysis_signals.valuation_rules).
-- ============================================================================

-- ----------------------------------------------------------------------------
--  Table: analysis_signals.valuation_performance  (the dated forecast runs)
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each security's valuation-rule forecast history at a month-end stride — standing on each month end, how high and how low a target curve went over the next one, two, three and five years, and how many rows into each window it took to reach those highs and lows: the rule's own curve (the PE level, or a bond yield spread already measured against its benchmark) and, as a second dimension, the security's underlying movement curve (the price chain, the raw yield — no benchmark); each dated run also records which side (cheap / expensive) was in force on its date.
-- tags: valuation, 估值, performance, 绩效, performance history, 绩效历史, forecast, 预测, forecast from date, 从日期预测, future highs and lows, 未来高低点, high, 高点, low, 低点, days to extreme, 到达极值天数, time to high, 到达高点天数, time to low, 到达低点天数, horizon, 周期, cheap, 便宜, expensive, 昂贵, side, 方向, month end, 月末, benchmark, 基准, spread, 利差, underlying, 标的, underlying curve, 标的曲线, price chain, 价格链

CREATE TABLE IF NOT EXISTS analysis_signals.valuation_performance (
    sec_type            SMALLINT  NOT NULL,  -- label code (static.label_dim 'sec_type')
    code                TEXT      NOT NULL,  -- the security (exact analysis_signals.valuation key)
    valuation_type      SMALLINT  NOT NULL,  -- label code (static.label_dim 'valuation_type')
    valuation_sub_type  SMALLINT  NOT NULL,  -- label code (static.label_dim 'valuation_sub_type')
    target              SMALLINT  NOT NULL,  -- label code (static.label_dim 'valuation_target')
    date                DATE      NOT NULL,  -- the run's date: a MONTH END of the curve
    horizon             SMALLINT  NOT NULL,  -- label code (static.label_dim 'valuation_horizon')
    side                SMALLINT,            -- label code (static.label_dim 'valuation_side'); NULL = neither side in force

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

    CONSTRAINT pk_valuation_performance PRIMARY KEY (
        code, sec_type, valuation_type, valuation_sub_type, target,
        horizon, date)
);

CREATE INDEX IF NOT EXISTS idx_valuation_performance_sec_type_date
    ON analysis_signals.valuation_performance (sec_type, valuation_type, date);

COMMENT ON TABLE  analysis_signals.valuation_performance IS 'The DATED FORECAST history of the Analysis Signals Valuation page''s rules at a month-end stride (2026-12-07, user-directed "the history run is for on a history date to do forecast" / "remove legacy lookback implementation" — it replaced the same day''s zone-entry statistics, which looked back at a side''s matured entries: no column of this table looks back). A RUN stands on a date D — each month''s last row of the rule''s curve — and states the HIGH and the LOW each TARGET curve reaches over the NEXT 1y / 2y / 3y / 5y rows after D, as a change vs the level AT D. Valuation does not trigger buy/sell: the run only records which SIDE was in force at D (side = the date''s own trailing rank inside a side''s zone; NULL = neither). TARGET 0 curve = the rule''s own valuation curve — a PE level as a % change (no benchmark), a spread level as a bp change (a benchmark offset already carried by the curve: credit minus treasury, yield minus policy). TARGET 1 underlying = the security''s UNDERLYING movement curve, no benchmark (user-directed 2026-12-07 "add another dim for underlying curve not pe no benchmark the curve 1,2,3,5 year highs and lows") — the raw close level (index / industry composite) or the chain of the source-published daily changes (etf / stock, split- and dividend-robust) on equity as a % change, the series'' RAW yield in bp on debt (the curve the spread was offset FROM — the offset is never re-applied); never the PE itself; it rides the curve''s row grid. Realized in full once the horizon''s rows have elapsed (fwd_rows = horizon_rows); LIVE — the extremes so far — while only part of the window exists (fwd_rows < horizon_rows); EMPTY below one month (user-directed "ok to set empty if less than one month": fewer than 21 rows after D leave fwd_high / fwd_low NULL, fwd_rows = the rows so far). Every month end is a run (the still-open newest month is not a month end yet). Each extreme also carries its FIRST-ARRIVAL OFFSET (fwd_high_rows / fwd_low_rows — 2026-12-07, user-directed "split the window to show since monthly end, how many days to pass to reach max/min over the window time": the grid-row offset after D at which the target first reached the extreme, NULL with the extreme). Written by analysis.analysis_signals.valuation''s evaluation step every run — every month end of each in-scope security re-measured and upserted in place, bit-stable across runs; past runs are the point of the table and are never purged.';
COMMENT ON COLUMN analysis_signals.valuation_performance.sec_type            IS 'Security type as its static.label_dim (''sec_type'' domain) SMALLINT code: 0 = etf, 1 = index, 2 = stock, 3 = industry, 4 = debt (the ''<curve>_<tenor>'' series).';
COMMENT ON COLUMN analysis_signals.valuation_performance.code               IS 'The security''s code (exact analysis_signals.valuation key; stock codes keep their exchange suffix).';
COMMENT ON COLUMN analysis_signals.valuation_performance.valuation_type     IS 'The VALUATION TYPE as its static.label_dim (''valuation_type'' domain) SMALLINT code of the rule the run forecasts for: 0 = pe, 1 = spread_treasury, 2 = spread_policy.';
COMMENT ON COLUMN analysis_signals.valuation_performance.valuation_sub_type IS 'The VALUATION SUB TYPE as its static.label_dim (''valuation_sub_type'' domain) SMALLINT code of the rule the run forecasts for: 0 = level.';
COMMENT ON COLUMN analysis_signals.valuation_performance.target            IS 'WHICH CURVE the forecast high / low are measured on, as its static.label_dim (''valuation_target'' domain) SMALLINT code: 0 = curve (the rule''s own valuation curve — the PE level, a spread level), 1 = underlying (the security''s UNDERLYING movement curve, no benchmark — the raw close level or the source daily-change chain on equity, the series'' raw yield in bp on debt; never the PE itself, the spread offset never re-applied; user-directed 2026-12-07). The run''s dates are always the rule''s own curve''s month ends.';
COMMENT ON COLUMN analysis_signals.valuation_performance.date               IS 'The RUN''s date — a MONTH END of the rule''s curve: each month''s last row (a month counts once a later row exists; the still-open newest month is not a month end yet). The run forecasts forward FROM this date. A re-run upserts the same date''s rows in place (the live windows grow); past runs are never purged.';
COMMENT ON COLUMN analysis_signals.valuation_performance.horizon            IS 'The FORECAST HORIZON as its static.label_dim (''valuation_horizon'' domain) SMALLINT code: 0 = 1y, 1 = 2y, 2 = 3y, 3 = 5y (the horizon in rows is horizon_rows).';
COMMENT ON COLUMN analysis_signals.valuation_performance.side               IS 'The VALUATION SIDE in force on the run''s date, as its static.label_dim (''valuation_side'' domain) SMALLINT code — whether the date''s own trailing rank sits in a side''s zone (the outer zone_frac of the own-history rank at the rule''s cheap end = 0 cheap (PE: the low end; a spread: the HIGH end), at the other end = 1 expensive); NULL = neither side in force (or the rank still inside its warm-up). A side is a reading recorded with the run, never a trigger — the forecast is one value per date x target x horizon, not per side.';
COMMENT ON COLUMN analysis_signals.valuation_performance.horizon_rows       IS 'The forecast horizon in rows (252 / 504 / 756 / 1260 = 1y / 2y / 3y / 5y): the forward window is the curve''s H grid rows AFTER the run''s date.';
COMMENT ON COLUMN analysis_signals.valuation_performance.fwd_high           IS 'THE FORECAST (user-directed 2026-12-07 "the run history per date should have forecast to future 1,2,3,5y" / "the history run is for on a history date to do forecast"): the highest level of the TARGET curve over the NEXT horizon rows AFTER the run''s date, as a % change of the level / a bp change vs the level AT the date. Realized once the horizon has elapsed; the extreme SO FAR while the window is partly in the future (fwd_rows < horizon_rows). NULL when fewer than 21 rows (one month) follow the date (user-directed "ok to set empty if less than one month"), when no usable level follows on the target, or when the level at the date itself is missing.';
COMMENT ON COLUMN analysis_signals.valuation_performance.fwd_low            IS 'The lowest level of the TARGET curve over the NEXT horizon rows after the run''s date (same units and the same NULL rules as fwd_high).';
COMMENT ON COLUMN analysis_signals.valuation_performance.fwd_high_rows      IS 'SINCE THE MONTH END, HOW MANY ROWS it took to reach the high over the window time (2026-12-07, user-directed "split the window to show since monthly end, how many days to pass to reach max/min over the window time"): the grid-row offset AFTER the run''s date at which the TARGET curve FIRST reaches fwd_high — the first occurrence (ties keep the earliest; 1 = the very next row after the date; the curve''s own row grid, 252 rows = 1y). On a live window the offset is within the rows so far and can still move as rows arrive. NULL wherever fwd_high itself is NULL (an empty forecast, or no usable level follows on the target).';
COMMENT ON COLUMN analysis_signals.valuation_performance.fwd_low_rows       IS 'The grid-row offset AFTER the run''s date at which the TARGET curve FIRST reaches fwd_low (the same definition as fwd_high_rows, for the low; NULL with fwd_low).';
COMMENT ON COLUMN analysis_signals.valuation_performance.fwd_rows           IS 'How many rows of the forward window exist at write time: horizon_rows once the horizon has fully elapsed (the forecast is complete); less for the newest month ends — their fwd_high / fwd_low are the live extremes so far, or NULL below 21 rows.';
COMMENT ON COLUMN analysis_signals.valuation_performance.rule_params        IS 'The forecast definition in force when the run was written (the target this row measures, its benchmark mode, the change unit, the month-end stride, the horizons in rows, the zone edge, the one-month minimum rows and the cheap end).';
