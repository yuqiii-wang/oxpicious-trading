-- ----------------------------------------------------------------------------
-- options_vol_index_stats — the NORMALIZED statistical layer of the 30-day
-- model-free vol index (each underlying's "VIX": analysis.options_vol_index).
-- A raw vol-index level has no context because volatility regimes shift, so
-- every column here places today's level: relative position (rolling
-- z-score, trailing-year percentile rank), term structure (a constant
-- 90-day twin — the "VIX3M" — and the 30/90 ratio) and the volatility risk
-- premium (implied minus realized). One row per options_vol_index row —
-- date-granular, no FK to options_expiry_identity.
--
-- DEFINITIONS (the 2026-12-09 VIX statistical guide; all windows count the
-- underlying's own TRADING sessions of options_vol_index):
--   vol_index_90d       100 * sqrt(variance_90d) — the options_vol_index
--                       methodology (compute/vix.py: OTM-strip variance
--                       replication per expiry, calendar-day T) interpolated
--                       to a constant 90 days: near = the largest DTE <= 90,
--                       far = the smallest DTE > 90. ADAPTATION: the venues
--                       list monthlies out to ~2-3 months and then only
--                       quarterlies, so the bracket can span up to a quarter
--                       (dte_near_90d / dte_far_90d record its width).
--   term_ratio_30_90    vol_index_30d / vol_index_90d. < 1 contango (the
--                       normal upward-sloping term structure; the guide's
--                       calm reading is < 0.95), > 1 backwardation (near-term
--                       fear priced above the medium term).
--   rv_20               20-session close-to-close realized vol of the
--                       underlying: std (ddof=1) of the daily log returns of
--                       analysis.options_spot_daily.close over the trailing 20
--                       rows * sqrt(252) * 100 — analysis.volatility.hv_20's
--                       definition on the vol index's own session calendar.
--   vrp_20              vol_index_30d - rv_20, in vol points. A wide positive
--                       spread = options rich vs realized movement.
--   vol_z_20 / vol_z_60 (vol_index_30d - rolling mean) / rolling std (ddof=1)
--                       over the trailing 20 / 60 sessions INCLUDING today.
--   vol_pct_rank_252    (count of the PRIOR 252 sessions with
--                       vol_index_30d strictly below today's) / 252, in 0..1.
--                       NULL until 252 prior sessions exist — an honest gap
--                       for the short ETF histories.
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each underlying's normalized vol-index statistics — rolling z-scores, the trailing-year percentile rank, the 90-day vol index with the 30/90 term-structure ratio, and the volatility risk premium of implied over realized vol.
-- tags: options, 期权, vol index, 波动率指数, vix, vix3m, term structure, 期限结构, contango, 升水, backwardation, 贴水, volatility risk premium, 波动率风险溢价, vrp, realized volatility, 已实现波动率, z-score, percentile rank, 分位排名, regime, 状态

CREATE TABLE IF NOT EXISTS analysis.options_vol_index_stats (
    date                      DATE          NOT NULL,
    underlying_code           TEXT          NOT NULL,

    -- term structure
    vol_index_90d             NUMERIC(10,2),    -- constant-90-day model-free IV in vol points (the VIX3M twin)
    dte_near_90d              INT,              -- calendar days to the near expiry of the 90-day bracket
    dte_far_90d               INT,              -- calendar days to the far expiry (NULL on the single-expiry fallback)
    term_ratio_30_90          NUMERIC(8,4),     -- vol_index_30d / vol_index_90d (< 1 contango, > 1 backwardation)

    -- volatility risk premium
    rv_20                     NUMERIC(10,4),    -- 20-session realized vol of the underlying, % annualized
    vrp_20                    NUMERIC(10,4),    -- vol_index_30d - rv_20, vol points

    -- relative position of today's level
    vol_z_20                  NUMERIC(10,4),    -- z-score over the trailing 20 sessions (incl. today)
    vol_z_60                  NUMERIC(10,4),    -- z-score over the trailing 60 sessions (incl. today)
    vol_pct_rank_252          NUMERIC(8,6),     -- share of the prior 252 sessions strictly below today (0..1)

    CONSTRAINT pk_options_vol_index_stats
        PRIMARY KEY (underlying_code, date)
) PARTITION BY HASH (underlying_code);

-- Native hash partitions (8) keyed on underlying_code — the shared util
-- (database/sql/00_partition_utils.sql); children are named _p00.._p07.
SELECT public.create_hash_partitions('analysis', 'options_vol_index_stats', 8);

COMMENT ON TABLE  analysis.options_vol_index_stats IS 'Normalized statistics of the 30-day model-free vol index (analysis.options_vol_index), one row per vol-index row: term structure (vol_index_90d = the same model-free methodology interpolated to a constant 90 days, the VIX3M twin; term_ratio_30_90 = vol_index_30d / vol_index_90d, < 1 contango / > 1 backwardation), the volatility risk premium (rv_20 = 20-session close-to-close realized vol of analysis.options_spot_daily, % annualized; vrp_20 = vol_index_30d - rv_20 in vol points) and the relative position of today''s level (vol_z_20 / vol_z_60 = (level - rolling mean) / rolling std incl. today; vol_pct_rank_252 = share of the PRIOR 252 sessions strictly below today). Windows count the underlying''s own vol-index sessions; vol_pct_rank_252 is NULL until 252 prior sessions exist. PK (underlying_code, date); no FK (date-granular). Built by analysis.options; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.options_vol_index_stats.vol_index_90d    IS '100 * sqrt(variance_90d): the options_vol_index methodology time-interpolated to a constant 90-day maturity (near = largest DTE <= 90, far = smallest DTE > 90), in vol points — the VIX3M twin of vol_index_30d.';
COMMENT ON COLUMN analysis.options_vol_index_stats.dte_near_90d     IS 'Calendar days to the near expiry of the 90-day bracket.';
COMMENT ON COLUMN analysis.options_vol_index_stats.dte_far_90d      IS 'Calendar days to the far expiry of the 90-day bracket (NULL when a single expiry stood in).';
COMMENT ON COLUMN analysis.options_vol_index_stats.term_ratio_30_90 IS 'vol_index_30d / vol_index_90d. Below 1 = contango (the normal upward term structure), above 1 = backwardation (near-term fear priced above the medium term).';
COMMENT ON COLUMN analysis.options_vol_index_stats.rv_20            IS '20-session close-to-close realized vol of the underlying: std (ddof=1) of the daily log returns of analysis.options_spot_daily.close over the trailing 20 vol-index sessions * sqrt(252) * 100 (percent annualized).';
COMMENT ON COLUMN analysis.options_vol_index_stats.vrp_20           IS 'Volatility risk premium: vol_index_30d - rv_20, in vol points. A wide positive spread = options are expensive relative to realized movement.';
COMMENT ON COLUMN analysis.options_vol_index_stats.vol_z_20         IS '(vol_index_30d - mean) / std (ddof=1) of the trailing 20 sessions INCLUDING today — the short-window mean-reversion z-score.';
COMMENT ON COLUMN analysis.options_vol_index_stats.vol_z_60         IS 'Same z-score over the trailing 60 sessions including today.';
COMMENT ON COLUMN analysis.options_vol_index_stats.vol_pct_rank_252 IS '(count of the prior 252 sessions with vol_index_30d strictly below today''s) / 252, in 0..1 — the one-year regime filter. NULL until 252 prior sessions exist.';

INSERT INTO analysis.analysis_identity (name, detail_name, summary_name, last_run_datetime, description) VALUES
    ('options_vol_index_stats', 'options_vol_index_stats', NULL, NOW(),
     'Normalized statistics of the 30-day model-free vol index (analysis.options_vol_index), one row per vol-index row: vol_index_90d (the same model-free methodology interpolated to a constant 90 days — the VIX3M twin) + term_ratio_30_90 (< 1 contango, > 1 backwardation); rv_20 (20-session realized vol of options_spot_daily, % annualized) + vrp_20 (vol_index_30d - rv_20); vol_z_20 / vol_z_60 (rolling z-scores incl. today) and vol_pct_rank_252 (share of the prior 252 sessions strictly below today; NULL until a full year of history). PK (underlying_code, date), no FK (date-granular). Built by analysis.options; all INSERTs in Python per project rule.')
ON CONFLICT (name) DO UPDATE SET
    detail_name       = EXCLUDED.detail_name,
    summary_name      = EXCLUDED.summary_name,
    last_run_datetime = NOW(),
    description       = EXCLUDED.description;
