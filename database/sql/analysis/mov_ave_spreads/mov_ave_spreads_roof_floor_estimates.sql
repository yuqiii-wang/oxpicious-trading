-- ============================================================================
--  mov_ave_spreads suite — QUANTITATIVE ROOF/FLOOR LEVEL ESTIMATES.
--  Shared conventions (sec_type handling, the NO-FK derived-data design,
--  rebuild semantics): see 01_mov_ave_spreads_detail.sql; the anchor
--  semantics feeding the trendline method: see
--  03_mov_ave_spreads_roof_and_floor_lines.sql.
-- ============================================================================

-- Drop any prior version so a re-run rebuilds the table from the CREATE
-- below. The table is derived data — fully recomputed by the next
-- analysis.mov_ave_spread run (the incremental missing-date check sees
-- every date missing after the DROP; the registry row re-registers via
-- the runtime upsert_analysis_identity).
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Quantitative resistance/support estimates per day and lookback — five methods (trendline, donchian, quantile, channel, bollinger) plus their consensus.
-- tags: roof floor, 顶底, resistance, 压力位, support, 支撑位, estimate, 估计

DROP TABLE IF EXISTS analysis.mov_ave_spreads_roof_floor_estimates CASCADE;

-- ----------------------------------------------------------------------------
--  Table: analysis.mov_ave_spreads_roof_floor_estimates  (LONG format)
--    One row per (sec_type, code, date, period, method): the ESTIMATED
--    roof (resistance) and floor (support) price LEVEL AT `date` under one
--    quantitative method, computed from the rolling window of `period`
--    trading days ENDING at `date` (strictly causal — no lookahead past
--    `date`). period ∈ {60, 120, 252, 504, 756, 1260} (the roof/floor
--    windows; the 20d window is not a roof/floor window). method is the
--    static.label_dim 'roof_floor_method' SMALLINT code:
--
--      0 trendline  — the roof/floor LINE through the window's (top, 2nd)
--                     anchors (03_...roof_and_floor_lines.sql semantics),
--                     EXTRAPOLATED to `date`:
--                     roof = high_2nd + high_line_slope × days_since_last_high
--                     (the 2nd anchor value stepped forward by the line's
--                     slope; NULL whenever the anchors do not determine a
--                     line). The repo's own structural method.
--      1 donchian   — Donchian channel bounds: the MAXIMUM intraday high /
--                     MINIMUM intraday low of the window (the hard channel
--                     edge; classic breakout system levels).
--      2 quantile   — rolling close-quantile band: the 90th / 10th
--                     percentile of valid closes in the window (a
--                     distributional envelope — where price spent the
--                     window's upper/lower deciles).
--      3 channel    — linear-regression channel: OLS of valid closes on
--                     trading-day position over the window, evaluated at
--                     `date`, ± 2 × residual σ (a sloped Raff-style
--                     channel; needs ≥ 3 valid closes).
--      4 boll       — Bollinger-style band at the window: SMA(close,
--                     period) ± 2 × population σ (the flat band around
--                     the window mean).
--      5 median     — the per-(date, period) MEDIAN of methods 0..4's
--                     roof / floor values (NaN-skipping; the robust
--                     cross-method consensus row — NULL when every method
--                     is NULL).
--
--  All methods use the same window region rule as the anchors:
--  [max(0, i-period+1), i] in trading-day positions (partial windows at a
--  code's history start; NaN closes skipped).
--
--  Columns:
--    sec_type, code, date, period, method  — PK (method = its
--                         static.label_dim 'roof_floor_method' SMALLINT
--                         code; label decode joins static.label_dim on
--                         (domain, code))
--    today_close           — close price on `date` (the estimate reference)
--    roof_estimate         — the estimated RESISTANCE level at `date`
--    floor_estimate        — the estimated SUPPORT level at `date`
--    is_recently_breached  — TRUE when ALL of the last 5 trading days
--                            closed beyond the d−5 line (see the column
--                            comment)
--
--  Populated by the internal estimate step of `analysis.mov_ave_spread`
--  (roof_floor_estimate step package). Reuses the same source DataFrame
--  as the parent pipeline — no second DB round-trip.
-- ----------------------------------------------------------------------------
CREATE TABLE analysis.mov_ave_spreads_roof_floor_estimates (
    sec_type          SMALLINT     NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock 3=industry
    code              TEXT         NOT NULL,
    date              DATE         NOT NULL,
    period            INTEGER      NOT NULL,  -- window size in trading days: {60, 120, 252, 504, 756, 1260}
    method            SMALLINT     NOT NULL,  -- label code (static.label_dim 'roof_floor_method')

    today_close       NUMERIC(30,6) NOT NULL,
    roof_estimate     NUMERIC(30,6),
    floor_estimate    NUMERIC(30,6),
    is_recently_breached BOOLEAN NOT NULL DEFAULT FALSE,

    CONSTRAINT pk_mov_ave_spreads_roof_floor_estimates
        PRIMARY KEY (code, sec_type, date, period, method)
) PARTITION BY HASH (code);

-- Native hash partitions (32) keyed on code — created via the shared util
-- (database/sql/00_partition_utils.sql); children are named _p00.._p31
SELECT public.create_hash_partitions('analysis', 'mov_ave_spreads_roof_floor_estimates', 32);

-- sec_type/date access path (2026-12-08, monitor.sql_audit): the
-- date-axis probes (DISTINCT date / MAX(date) / per-date counts —
-- _common/pre_check_and_load/missing_dates.py, the step target
-- resolvers, the freshness checks) filter sec_type (+ date), which
-- neither the code-led PK nor hash-of-code partitioning serves — every
-- probe was a parallel seq scan of the 61 GB heap (164s avg per
-- DISTINCT-date call). PG17 has no index skip scan, so the DISTINCT-date
-- helpers additionally run as recursive-CTE loose index scans.
CREATE INDEX IF NOT EXISTS idx_mov_ave_spreads_roof_floor_estimates_sec_type_date
    ON analysis.mov_ave_spreads_roof_floor_estimates (sec_type, date);

-- The rf_break family's nightly input fetch (sec_type + code list +
-- methods 1 donchian / 5 median, levels pivoted per (period, method)):
-- the PK serves no leg of that predicate and the planner seq-scanned the
-- whole table per run (433s avg). Partial on the fetch's exact method
-- set — the other methods' rows never maintain it; the INCLUDEd level
-- columns make the fetch index-only. period + method JOIN THE KEY
-- (2026-12-09): the fetch's FILTER aggregation discriminates on both, so
-- without them in the index the scan cannot be index-only and pays a
-- heap visit per row — the per-code lateral rewrite of the fetch
-- (rf_inputs.sql) measured 120s for the 523-index universe on the
-- (sec_type, code, date)-key shape; with the full key the ordered
-- 12-row (period, method) groups per (code, date) read straight off the
-- index (visibility map 90-96% set — true index-only scans).
CREATE INDEX IF NOT EXISTS idx_mov_ave_spreads_roof_floor_estimates_rf_inputs
    ON analysis.mov_ave_spreads_roof_floor_estimates (sec_type, code, date, period, method)
    INCLUDE (today_close, roof_estimate, floor_estimate)
    WHERE method IN (1, 5);

COMMENT ON TABLE  analysis.mov_ave_spreads_roof_floor_estimates IS 'Quantitative roof/floor level estimates (LONG format): one row per (sec_type, code, date, period, method) with the estimated resistance (roof_estimate) / support (floor_estimate) price level AT `date` under one quantitative method, computed from the strictly-causal rolling window of `period` ∈ {60, 120, 252, 504, 756, 1260} trading days ending at `date`. method is its static.label_dim (''roof_floor_method'') SMALLINT code: 0 trendline (the roof/floor anchor LINE of mov_ave_spreads_roof_and_floor_lines extrapolated to `date`: high_2nd + high_line_slope × days_since_last_high on each side), 1 donchian (window max intraday high / min intraday low), 2 quantile (rolling 90th/10th percentile of valid closes), 3 channel (OLS close-on-position regression fit at `date` ± 2 residual σ, ≥3 valid closes), 4 boll (SMA(period) ± 2 population σ), 5 median (the NaN-skipping median of methods 0-4 per (date, period) — the cross-method consensus). Same window region rule as the anchors: [max(0, i-period+1), i] in trading-day positions; partial windows at history start; NaN closes skipped. Source: same DataFrame as the mov_ave_spread parent pipeline (no second DB round-trip). sec_type ∈ {etf, index, stock}.';
COMMENT ON COLUMN analysis.mov_ave_spreads_roof_floor_estimates.sec_type IS 'Security type as its static.label_dim (''sec_type'' domain) SMALLINT code: 0 = etf (ETF), 1 = index (CSI-style index), 2 = stock (individual equity), 3 = industry (composite industry).';
COMMENT ON COLUMN analysis.mov_ave_spreads_roof_floor_estimates.code IS 'Ticker. ETFs bare 6-digit (e.g. "510050"); indices bare code (e.g. "000300"); stocks keep their exchange suffix (e.g. "600008.SS").';
COMMENT ON COLUMN analysis.mov_ave_spreads_roof_floor_estimates.date IS 'Business date (trading day) the estimate applies AT — every method reads only the window ending at this date (strictly causal).';
COMMENT ON COLUMN analysis.mov_ave_spreads_roof_floor_estimates.period IS 'Rolling-window size in trading days: one of {60, 120, 252, 504, 756, 1260}. Part of the PK — the long format stores one row per (code, sec_type, date, period, method).';
COMMENT ON COLUMN analysis.mov_ave_spreads_roof_floor_estimates.method IS 'The quantitative estimate method as its static.label_dim (''roof_floor_method'') SMALLINT code: 0 = trendline (anchor-line extrapolation), 1 = donchian (window extremes), 2 = quantile (close quantile band), 3 = channel (linear-regression channel), 4 = boll (Bollinger-style band at the window), 5 = median (cross-method consensus).';
COMMENT ON COLUMN analysis.mov_ave_spreads_roof_floor_estimates.today_close IS 'Close price on `date` (COALESCE(adj_close, close) for ETFs; close for index/stock). NOT NULL.';
COMMENT ON COLUMN analysis.mov_ave_spreads_roof_floor_estimates.roof_estimate IS 'The estimated RESISTANCE (roof) price level at `date` under this row''s method — see the method codes in the table comment. NULL when the method cannot determine a level for this window (e.g. trendline with no 2nd anchor, channel with < 3 valid closes).';
COMMENT ON COLUMN analysis.mov_ave_spreads_roof_floor_estimates.floor_estimate IS 'The estimated SUPPORT (floor) price level at `date` under this row''s method — see the method codes in the table comment. NULL when the method cannot determine a level for this window.';
COMMENT ON COLUMN analysis.mov_ave_spreads_roof_floor_estimates.is_recently_breached IS 'Level-breach state of the estimate LINE AS IT STOOD 5 trading days ago: TRUE when ALL of the row''s LAST 5 trading days (the span ending at `date`, inclusive) closed BEYOND that fixed d−5 level — roof side: today_close > the same (code, period, method) row''s roof_estimate 5 trading days earlier on every one of the 5 days, OR floor side: today_close < that floor_estimate on every one of the 5 days. FALSE (the default) otherwise: fewer than 5 rows of history for the code, a NULL d−5 level (no line to breach), or any non-breach day inside the span. The span is measured against the FIXED d−5 level — not the daily-moving estimate — so a rolling line that merely tracks price does not self-breach; a TRUE row marks a persistent 5-day breakout beyond (roof) / breakdown below (floor) the level as it stood when the span began.';

-- Per-partition autovacuum/analyze tuning: the defaults (vacuum_scale_factor
-- 0.2, analyze 0.1) on ~10M-row partitions mean autovacuum fires only after
-- millions of changed rows — the daily COPY delta (~200K stock + 76K etf +
-- 19K index rows/day) NEVER reaches it, so every partition shows
-- last_autovacuum/last_autoanalyze = NULL with n_live_tup stale by orders of
-- magnitude, the visibility map stays dirty (index-only scans degrade to
-- heap fetches — the rf_break covering-index reads and the date-scan
-- planners), and the planner works from garbage row counts (the slow-SQL
-- audit 2026-12-14). 0.02/0.01 of a ~10M-row partition ≈ one trading day of
-- deltas, with row floors so young partitions still collect.
DO $$
DECLARE part text;
BEGIN
  FOR part IN
    SELECT c.relname FROM pg_inherits i
    JOIN pg_class c ON c.oid = i.inhrelid
    JOIN pg_class p ON p.oid = i.inhparent
    JOIN pg_namespace n ON n.oid = p.relnamespace
    WHERE n.nspname = 'analysis'
      AND p.relname = 'mov_ave_spreads_roof_floor_estimates'
  LOOP
    EXECUTE format(
      'ALTER TABLE analysis.%I SET (autovacuum_vacuum_scale_factor = 0.02,
                                    autovacuum_vacuum_threshold = 50000,
                                    autovacuum_analyze_scale_factor = 0.01,
                                    autovacuum_analyze_threshold = 10000)',
      part);
  END LOOP;
END $$;
