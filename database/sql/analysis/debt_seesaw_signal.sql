-- ============================================================================
--  Debt Stock-Bond See-Saw signal (股债跷跷板) — one row per (curve,
--  tenor, trading day): the ChinaBond yield series' own see-saw rule
--  classes (the DEBT side of the see-saw; the EQUITY side is the
--  analysis_signals `seesaw` family). The PolicyBoundStep precedent —
--  the computation lives in this pipeline, the Short-Term Movs debt
--  panel renders.
--
--    Table: analysis.debt_seesaw_signal
--    PK: (curve, tenor, date)
--  POPULATION
--    analysis.debt_analytics (Python module). Per project rule, ALL
--    INSERTs are in Python — no raw INSERT...SELECT SQL in this file.
--    Incremental by missing (curve, tenor, date) keys; --force
--    truncates and regenerates.
--
--  THE RULE CLASSES (2026-12-07, user-directed "study Stock-Bond
--  See-Saw and implement it to analysis signal short term tech to debt
--  and reversely non-debt as new signal rules"; REFACTORED 2026-12-13
--  onto temp_scripts/debt_seesaw_density_study_2026-12-13.py after the
--  shipped pair measured ~1.1 events/series/yr with the BUY
--  structurally once-per-cycle; event_rule carries the class, label_dim
--  'debt_ss_rule'):
--    BUY  (event_action 0) high_turn — the yield back inside its
--         point-in-time trailing-year band (the 10/90 percentiles of
--         the PRIOR 252 rows, shifted one row) after >= 3 rows above it
--         (+0.134%/event t +19.8 hit 91.3%, 0.73 ev/y — 2.4x the old
--         5-row/5% rule's 0.30); high_turn_deep GRADES the same day
--         when the ended streak was >= 5 rows above the 5/95 band
--         (+0.177% hit 93.6% — the old rule's population as a subset);
--         high_turn_120 — the same turn on the trailing-120 quarter
--         band (+0.130% t +24.4, 1.53 ev/y, every year 2020-26
--         positive).
--    SELL (event_action 1) blowoff_floor — the DRIVER's blow-off in the
--         FLOOR ZONE — the equity driver (config seesaw_signal_driver_
--         code, 000300 沪深300) with its Wilder RSI(10) past its own
--         shifted trailing-10y top-2% bar, episode-first (K=5 memory on
--         the joint condition: -0.180%/event t -9.2 vs the K=1
--         restarts' -0.058), while yield_pos <= 1/3 (the bottom third =
--         the bond at its all-year-high price) AND the see-saw gate is
--         on (seesaw_c120 > 0.05 — every tier measures stronger with
--         it, the 2026-12-07 round-2 placebo reproduced). The
--         risk-appetite rotation lifting yields off the floor.
--  HONEST NEGATIVES (measured 2026-12-13, not shipped): the deep-floor
--  SELL grade (dlo <= +10bp) is WEAKER than its parent under K=5 + the
--  gate (-0.114% vs -0.180%); the driver SURGE tier (20-row return >=
--  2 sigma x floor) is a 2026 loser (+0.128%/event — the bond rallies
--  after); the c120 > +0.3 股债双牛 guard adds nothing on the composed
--  stance; the flight-to-quality equity-driven bond BUY stays rejected
--  (the 2026-12-07 study).
--  stance = the last event's action (the fresher SELL wins a same-day
--  both-trigger); NULL before the first event — the type makes no
--  default claim. stance / event_action are static.label_dim 'action'
--  codes (0 buy | 1 sell). hi_streak / hi_turn / driver_blowoff are 0/1
--  state flags.
--  ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The Stock-Bond See-Saw (股债跷跷板) signal per ChinaBond yield series per trading day — the bond's own see-saw rule classes: the yield-high turn ladder on the trailing-year and quarter bands (BUY, graded deep) and the equity driver's blow-off in the yield's bottom-third zone with the see-saw correlation gate on (SELL, episode-first), with the driver's RSI state, the correlation gauges and the band/level context riding every row.
-- tags: debt, 债券, stock bond seesaw, 股债跷跷板, yield high turn, 收益率高位反转, blow-off, 吹顶, risk appetite, 风险偏好, bond signal, 债券信号, treasury yield, 国债收益率, credit spread, 信用利差, yield streak, 收益率连击, buy sell signal, 买卖信号, asset rotation, 大类资产轮动

CREATE TABLE IF NOT EXISTS analysis.debt_seesaw_signal (
    curve                     TEXT          NOT NULL,  -- the curve key (static.debt_classification.code — cgb / the credit curves)
    tenor                     SMALLINT      NOT NULL,  -- the 'bond_tenor' label code
    date                      DATE          NOT NULL,

    yield_pct                 NUMERIC(8,4)  NOT NULL,  -- the series' yield, %
    driver_code               TEXT          NOT NULL,  -- the equity driver (config seesaw_signal_driver_code — 000300 沪深300)
    driver_rsi                NUMERIC(10,6),           -- the driver's Wilder RSI(10) on the date, NULL where it did not trade
    driver_rsi_bar            NUMERIC(10,6),           -- its shifted trailing-10y top-2% bar
    driver_blowoff            SMALLINT,                -- 1 = the RSI past its bar on the date, 0/NULL otherwise
    seesaw_c60                NUMERIC(8,6),            -- rolling corr(driver return, Δyield bp) over 60 pair rows, >= 30 pairs
    seesaw_c120               NUMERIC(8,6),            -- the same over 120 pair rows (the regime gate reads > 0.05)
    yield_pos                 NUMERIC(8,6),            -- the yield's position in its trailing-252-row range (0 = the low)
    yield_dlo_bp              NUMERIC(10,6),           -- bp above the trailing-252-row low (0 = a new year low)
    band_hi_pct               NUMERIC(8,4),            -- the REGULAR band's high (the prior-252-row 90th pct, shifted 1 — the 10/90 band the turn rule reads)
    hi_streak                 SMALLINT,                -- 1 = the yield above the band high on the date
    high_run                  SMALLINT,                -- the streak's run ending at the PRIOR row
    hi_turn                   SMALLINT,                -- 1 = back inside the band after >= 3 rows above (the BUY trigger)
    stance                    SMALLINT,                -- the held stance: static.label_dim 'action' (0 buy | 1 sell); NULL before the first event
    event_action              SMALLINT,                -- the day's event: 'action' (0 buy | 1 sell); NULL off the trigger days
    event_rule                SMALLINT,                -- the fired rule class — label_dim 'debt_ss_rule' code (0 high_turn | 1 high_turn_deep | 2 high_turn_120 | 3 blowoff_floor); non-NULL only where event_action is non-NULL

    CONSTRAINT pk_debt_seesaw_signal PRIMARY KEY (curve, tenor, date)
);

CREATE INDEX IF NOT EXISTS idx_debt_seesaw_signal_date
    ON analysis.debt_seesaw_signal (date);

COMMENT ON TABLE  analysis.debt_seesaw_signal IS 'Stock-Bond See-Saw (股债跷跷板) signal per ChinaBond yield series per trading day (curve x tenor x date): BUY on the yield-high turn ladder (back inside its point-in-time trailing-year 10/90 band after >= 3 rows above, graded deep at the 5/95-band streak, plus the trailing-120 quarter-band turn — the bond at its all-year low turning up) and SELL on the equity driver''s blow-off (its RSI past its own shifted top-tail bar) episode-first (K=5) while the yield sits in its bottom-third trailing-year zone with the see-saw correlation gate on (c120 > 0.05 — the risk-appetite rotation lifting yields off the floor). stance = the last event''s action (NULL before the first event). Built by analysis.debt_analytics (the SeesawSignalStep; driver config seesaw_signal_driver_code = 000300); the equity side of the see-saw is the analysis_signals `seesaw` family. Measured temp_scripts/debt_seesaw_density_study_2026-12-13.py (+ the 2026-12-07 studies); all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.debt_seesaw_signal.curve        IS 'The curve key (static.debt_classification.code) — the ChinaBond treasury curve cgb and the credit curves, every (curve, tenor) series the roof/floor registry publishes.';
COMMENT ON COLUMN analysis.debt_seesaw_signal.tenor        IS 'The ''bond_tenor'' label code (the series'' tenor).';
COMMENT ON COLUMN analysis.debt_seesaw_signal.date         IS 'Trading date (one row per series per published yield).';
COMMENT ON COLUMN analysis.debt_seesaw_signal.yield_pct    IS 'The series'' yield on the date, % (the registry''s observation).';
COMMENT ON COLUMN analysis.debt_seesaw_signal.driver_code  IS 'The equity driver index (config seesaw_signal_driver_code — 000300 沪深300): the SELL rule''s blow-off leg and the corr gauges'' equity leg.';
COMMENT ON COLUMN analysis.debt_seesaw_signal.driver_rsi   IS 'The driver''s Wilder RSI(10) on the date (the shared analysis.trends kernel), NULL where the driver did not trade.';
COMMENT ON COLUMN analysis.debt_seesaw_signal.driver_rsi_bar IS 'The driver''s shifted trailing-2520-row top-2% RSI bar (the mov_rsi bar convention — no look-ahead).';
COMMENT ON COLUMN analysis.debt_seesaw_signal.driver_blowoff IS '1 = the driver''s RSI past its bar on the date (the blow-off state), 0/NULL otherwise.';
COMMENT ON COLUMN analysis.debt_seesaw_signal.seesaw_c60   IS 'Rolling Pearson corr of (driver daily return %, this series'' yield change bp) over the trailing 60 pair rows (>= 30 pairs) — the see-saw gauge, CONTEXT.';
COMMENT ON COLUMN analysis.debt_seesaw_signal.seesaw_c120  IS 'The same corr over the trailing 120 pair rows (>= 60 pairs) — the SELL rule''s gate reads > 0.05 (the measured stronger tier).';
COMMENT ON COLUMN analysis.debt_seesaw_signal.yield_pos    IS 'The yield''s position in its trailing-252-row range (0 = the low, 1 = the high; NULL in a flat window) — the SELL gate reads <= 1/3.';
COMMENT ON COLUMN analysis.debt_seesaw_signal.yield_dlo_bp IS 'bp ABOVE the trailing-252-row low (0 = a new year low — the bond at its all-year HIGH price); rides every SELL event as the floor context.';
COMMENT ON COLUMN analysis.debt_seesaw_signal.band_hi_pct  IS 'The REGULAR band''s high: the 90th percentile of the PRIOR 252 rows, SHIFTED one row (no look-ahead) — the 10/90 band the turn rule reads (the deep grade''s 5/95 band and the 120-row quarter band are engine-side).';
COMMENT ON COLUMN analysis.debt_seesaw_signal.hi_streak    IS '1 = the yield above the band high on the date (the HIGH streak state).';
COMMENT ON COLUMN analysis.debt_seesaw_signal.high_run     IS 'The streak''s run of consecutive above-band rows ending at the PRIOR row (the turn''s evidence — the run that just ended).';
COMMENT ON COLUMN analysis.debt_seesaw_signal.hi_turn      IS '1 = the yield back inside the band after >= 3 rows above it — THE BUY TRIGGER (the yield-high turn).';
COMMENT ON COLUMN analysis.debt_seesaw_signal.stance       IS 'The held stance: static.label_dim ''action'' codes (0 buy | 1 sell) — the last event''s action; NULL before the first event (the type makes no default claim).';
COMMENT ON COLUMN analysis.debt_seesaw_signal.event_action IS 'The day''s event: static.label_dim ''action'' codes (0 buy = the yield-high turn ladder | 1 sell = the driver blow-off in the gated floor zone); NULL off the trigger days.';
COMMENT ON COLUMN analysis.debt_seesaw_signal.event_rule   IS 'The fired rule class — label_dim ''debt_ss_rule'' code: 0 high_turn (the year-band turn), 1 high_turn_deep (the ended streak was the 5/95-band >= 5-row run), 2 high_turn_120 (the quarter-band turn), 3 blowoff_floor (the gated driver rotation). Non-NULL only where event_action is non-NULL. Reference: temp_scripts/debt_seesaw_density_study_2026-12-13.py SECTION 5.';
