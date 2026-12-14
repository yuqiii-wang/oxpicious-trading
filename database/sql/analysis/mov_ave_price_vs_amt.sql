-- ============================================================================
--  Table: analysis.mov_ave_price_vs_amt
--
--  Per-(code, date) Price × Trading-Amount STATE registry of the
--  mov_ave_spread analysis (price_vs_amt.py internal step): every day
--  whose state inputs are valid joins EXACTLY ONE of the 15
--  price-speed × amount-state categories. This is the px_vol family's
--  DATE-LEVEL record — the MA-Spread UI's Px-Vol States date shading
--  reads it.
--
--  A (code, date) gets a row when BOTH legs are computable with
--  information available at that day (every rolling stat is shifted
--  1 row → no look-ahead; the feature layer lives in this package —
--  analysis.mov_ave_spread.px_vol):
--
--    px_speed — the day's 1-row fractional price change ret_1d,
--               standardized by the code's OWN trailing σ:
--                 t = ret_1d / σ_ret(code, 252 rows ending t-1)
--               (σ_ret = rolling 252-row sample std ddof=1 of ret_1d,
--               min_periods 60, shifted 1 row):
--                 sharp_up : t >  k_sharp   (default 2.00)
--                 slow_up  : k_slow_up < t <= k_sharp  (1.26 / 2.00)
--                 flat     : -k_slow_dn <= t <= k_slow_up  (-1.29 / 1.26)
--                 slow_dn  : -k_sharp <= t < -k_slow_dn (-2.00 / -1.29)
--                 sharp_dn : t < -k_sharp
--               No row when σ_ret is NaN or below sigma_floor (0.005 —
--               bond-like indices are excluded).
--
--    vol_state — the day's trading-amount LEVEL z-scored by the code's
--               own trailing distribution (what heavy/shrink claim —
--               the LEVEL statement; NOT a 5-day surge):
--                 z = (log(trading_amount[t]) - μ) / σ   with μ/σ =
--                 rolling 252-row (min_periods 60, ddof=1) moments of
--                 log(trading_amount), shifted 1 row:
--                 heavy  : z >  z_heavy   (default 2.00)
--                 normal : z_shrink <= z <= z_heavy  (-0.92 / 2.00)
--                 shrink : z <  z_shrink  (default -0.92)
--               NULL trading_amount → no row. amt_metric records the
--               vol leg's definition ('log_level'; the retired
--               'ratio5d' 量比-ratio z fired heavy on drought bounces
--               — amount far below the code's level — and is guarded
--               against by the consumer-side audit).
--
--  side per speed: top (up speeds) / bottom (down speeds) /
--  flat — the reversal direction of the px_vol side semantics. The
--  state values (px_t / px_z / ret_1d / px_sigma / amt_ratio) are
--  recorded so consumers can compute means without re-deriving the
--  features.
--
--  The threshold columns are RECORDED BUILD PARAMETERS: NOT part of
--  the PK — rebuilding with different values requires --force.
--
--  REBUILD SEMANTICS (market_hypes precedent): rows are rebuilt
--  WHOLESALE per sec_type (or per --code) on every mov_ave_spread run —
--  ETF adj_close back-adjustments (dividends) rewrite the whole price
--  history, so per-date incremental upserts cannot be trusted.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each security-day's price-speed × volume-state category — how the day's move and trading amount sit versus their own trailing-year distributions (the 量价配合/背离 cell: 价涨量缩, 放量突破 …).
-- tags: price volume, 量价, state, 状态, trading amount, 成交额, momentum, 动量, 量价关系, 量价配合, 背离, 放量, 缩量, volume state, 量能


CREATE TABLE IF NOT EXISTS analysis.mov_ave_price_vs_amt (
    sec_type        SMALLINT     NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock 3=industry
    code            TEXT         NOT NULL,
    date            DATE         NOT NULL,  -- the state day

    px_speed        SMALLINT     NOT NULL,  -- label code (static.label_dim 'px_speed'): 0=sharp_dn 1=slow_dn 2=flat 3=slow_up 4=sharp_up
    vol_state       SMALLINT     NOT NULL,  -- label code (static.label_dim 'vol_state'): 0=shrink 1=normal 2=heavy
    side            SMALLINT     NOT NULL,  -- label code (static.label_dim 'side'): 0=top (up speeds) | 1=bottom (down speeds) | 2=flat

    -- Recorded state values (the category's evidence, no look-ahead).
    px_t            DOUBLE PRECISION NOT NULL,  -- ret_1d / px_sigma (σ-standardized price speed)
    px_z            DOUBLE PRECISION NOT NULL,  -- z-scored log trading-amount LEVEL (amount state)
    ret_1d          DOUBLE PRECISION NOT NULL,  -- 1-row fractional price change
    px_sigma        DOUBLE PRECISION NOT NULL,  -- rolling-252 σ_ret (ddof=1, min 60, shifted 1 row)
    amt_ratio       DOUBLE PRECISION,  -- classic 量比: trading_amount / mean(trading_amount[t-5..t-1]) — evidence only; NULL when the 5-row base has missing trading_amount rows (the level state does not consume it)

    -- Recorded build parameters (NOT PK — provenance; a rebuild with
    -- different values requires --force; consumers verify).
    sigma_window    INTEGER      NOT NULL DEFAULT 252,
    lb_window       INTEGER      NOT NULL DEFAULT 5,
    k_slow_up       NUMERIC(4,2) NOT NULL DEFAULT 1.26,
    k_slow_dn       NUMERIC(4,2) NOT NULL DEFAULT 1.29,
    k_sharp         NUMERIC(4,2) NOT NULL DEFAULT 2.00,
    z_heavy         NUMERIC(4,2) NOT NULL DEFAULT 2.00,
    z_shrink        NUMERIC(4,2) NOT NULL DEFAULT -0.92,
    sigma_floor     NUMERIC(6,4) NOT NULL DEFAULT 0.005,
    amt_metric      TEXT         NOT NULL DEFAULT 'log_level',  -- vol leg definition: 'log_level' | 'ratio5d' (retired)

    CONSTRAINT pk_mov_ave_price_vs_amt PRIMARY KEY (sec_type, code, date)
) PARTITION BY HASH (code);

SELECT public.create_hash_partitions('analysis', 'mov_ave_price_vs_amt', 16);


-- sec_type/date access path (2026-12-08, monitor.sql_audit): the shared
-- date-axis probes (DISTINCT date / MAX(date) —
-- _common/pre_check_and_load/missing_dates.py, the step target
-- resolvers) filter sec_type (+ candidate dates), which the code-led PK
-- cannot serve; each probe was a full scan of this table. The probe is
-- candidate-bounded (see missing_dates.py), so this index turns it into
-- a handful of seeks.
CREATE INDEX IF NOT EXISTS idx_mov_ave_price_vs_amt_sec_type_date
    ON analysis.mov_ave_price_vs_amt (sec_type, date);

-- ----------------------------------------------------------------------------
--  Comments
-- ----------------------------------------------------------------------------
COMMENT ON TABLE analysis.mov_ave_price_vs_amt IS 'Per-(code, date) Price × Trading-Amount state registry (mov_ave_spread internal step): every day with valid inputs joins exactly ONE of the 15 px_speed × vol_state categories — σ-standardized 1-day price change (t = ret_1d / rolling-252 σ_ret ddof=1, min 60, shifted 1 row; σ floor 0.005 excludes bond-like codes) × z-scored log trading-amount LEVEL (z vs rolling-252 moments of log(trading_amount), shifted 1 row — a LEVEL statement vs the code''s own trailing-year amount distribution). The px_vol family''s date-level record; the MA-Spread UI shading reads this table. Same price convention as the parent analysis (ETF = COALESCE(adj_close, close)). Populated by python -m analysis.mov_ave_spread (price_vs_amt.py step, wholesale per sec_type).';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.sec_type IS 'Security type as its static.label_dim (''sec_type'' domain) SMALLINT code: 0 = etf (ETF), 1 = index (CSI-style index), 2 = stock (individual equity), 3 = industry (composite industry).';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.code IS 'Ticker. ETFs bare 6-digit (e.g. "510050"); indices bare code (e.g. "000300"); stocks keep their exchange suffix (e.g. "600008.SS").';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.date IS 'The state day. States are backward-looking (all rolling stats shifted 1 row), but rows are rebuilt wholesale per sec_type because ETF adj_close back-adjustments rewrite price history.';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.px_speed IS 'Price-speed state: t = ret_1d / σ_ret(code, 252 rows ending t-1, min 60, ddof=1). sharp_up t > 2.0; slow_up 1.26 < t <= 2.0; flat -1.29 <= t <= 1.26; slow_dn -2.0 <= t < -1.29; sharp_dn t < -2.0. Never fires when σ_ret is NaN or below sigma_floor (0.005).';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.vol_state IS 'Trading-amount state: z = (log(trading_amount[t]) - μ) / σ where μ/σ are the rolling-252 (min 60, ddof=1) moments of log(trading_amount), shifted 1 row — a LEVEL statement vs the code''s own trailing-year amount distribution. heavy z > 2.0; normal -0.92 <= z <= 2.0; shrink z < -0.92. NULL trading_amount → no row.';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.side IS 'Reversal side of the px_vol family: top (sharp_up/slow_up — reversal = n-day change below -reverse_threshold), bottom (slow_dn/sharp_dn — reversal above +reverse_threshold), flat (no directional claim).';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.px_t IS 'The day''s σ-standardized price speed t = ret_1d / px_sigma (recorded so consumers compute bucket mean_t without re-deriving features).';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.px_z IS 'The day''s z-scored log trading-amount LEVEL (recorded for the buckets'' mean_z).';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.ret_1d IS '1-row fractional price change of the code''s own price series (COALESCE(adj_close, close) for ETF).';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.px_sigma IS 'The σ_ret bar the day''s ret_1d was standardized by: rolling-252-row sample std (ddof=1, min_periods 60) of ret_1d, SHIFTED 1 row.';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.amt_ratio IS 'amt_ratio (the classic 量比): trading_amount[t] / mean(trading_amount[t-5..t-1]) — recorded as EVIDENCE only since the log_level refactor (the vol state does not consume it; the ratio z fired heavy on drought bounces).';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.sigma_window IS 'Recorded build parameter: rolling window (rows, min_periods 60, ddof=1) of σ_ret and of the log-amount level moments. Default 252.';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.lb_window IS 'Recorded build parameter: 量比 base window — amt_ratio = trading_amount[t] / mean(trading_amount[t-lb_window..t-1]); evidence-only since the log_level refactor. Default 5.';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.k_slow_up IS 'Recorded build parameter: slow_up lower t-bar (default 1.26).';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.k_slow_dn IS 'Recorded build parameter: slow_dn upper |t|-bar (default 1.29).';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.k_sharp IS 'Recorded build parameter: sharp vs slow t-bar (default 2.00).';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.z_heavy IS 'Recorded build parameter: heavy (放量) z-bar (default 2.00).';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.z_shrink IS 'Recorded build parameter: shrink (缩量) z-bar (default -0.92).';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.sigma_floor IS 'Recorded build parameter: minimum σ_ret for a day to join any category (default 0.005 — bond-like indices excluded).';
COMMENT ON COLUMN analysis.mov_ave_price_vs_amt.amt_metric IS 'Recorded build parameter: the vol leg''s definition — ''log_level'' (px_z z-scores log trading_amount vs the code''s trailing moments) or ''ratio5d'' (RETIRED: z-scored 量比 vs its own moments; fired heavy on drought bounces). Consumers (assert_price_vs_amt_params) refuse registries built with a different metric than their constant.';
