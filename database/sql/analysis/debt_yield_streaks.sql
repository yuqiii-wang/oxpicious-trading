-- ============================================================================
--  Debt Yield Streaks (收益率破区间区间段) — one row per band-break
--  excursion STREAK of one ChinaBond yield series: (curve, tenor) x
--  (period, pct_type). The valuation-streaks pattern (analysis.pe_pct_
--  streaks, itself the mov_ave_high_low_pct_streaks pattern) applied to
--  the yield LEVEL: a HIGH streak = the yield is stretched vs its own
--  trailing history (yields historically HIGH); a LOW streak =
--  compressed (yields historically LOW).
--
--    Table: analysis.debt_yield_streaks
--    PK: (curve, tenor, period, pct_type, start_date, end_date) —
--    unpartitioned (excursion episodes are a sparse fraction of the
--    daily series; pe_pct_streaks precedent for small episode tables)
--
--  POPULATION
--    analysis.debt_analytics (Python module, steps/yield_streaks.py).
--    ALL INSERTs in Python. WHOLESALE rebuild on every run — unlike a
--    trailing-window table, EPISODES SHIFT when new observations arrive
--    (the last streak is open-ended until a 6+-observation in-band gap
--    or a side switch closes it; trailing in-band observations may
--    later become a bridged gap), so no PK-coverage diffing can
--    maintain this table. --force truncates + regenerates like the
--    other debt tables.
--
--  SERIES UNIVERSE
--    curve = static.debt_classification.code — the treasury curve
--    ('cgb', stats.debt_treasury cb_1y / cb_5y / cb_10y / cb_30y) plus
--    the 12 ChinaBond CREDIT curves (stats.debt_credit_curve) at the
--    standard tenors they publish of {1y, 3y, 5y, 10y} (NCD <= 1y, so
--    1y only). tenor = the 'bond_tenor' label code.
--
--  METRIC DEFINITIONS
--    Bands are MONTH-ANCHORED trailing percentiles, in-memory (not
--    stored — unlike the PE card, the UI re-detects shading from the
--    raw series): for each calendar month, anchor at the month's last
--    published observation and look back over `period` observations
--    (252 / 504 / 756 / 1260, min 252); low = pct-th percentile, high =
--    (100-pct)-th (pct_type 1 / 5 / 10). Each day is tested against its
--    OWN month's band: out-of-band = yield > band_high (side high) or
--    < band_low (side low). A streak is the maximal same-side run of
--    out-of-band observations where re-entries of up to 5 consecutive
--    published observations are bridged (they stay inside the span and
--    count in day_count); a longer gap or a side switch ends it.
--    start_date / end_date bound the FIRST / LAST out-of-band row.
--    band_high / band_low carry the END month's band values, so the
--    side is derived at query time exactly (a streak never switches
--    sides — the API's comparison decides). The debt curves publish
--    only on REAL interbank sessions (no ffilled vendor rows), so
--    spans / gap tolerance / day_count count PUBLISHED observations —
--    no stock-calendar filter (unlike the PE streaks, whose detail
--    frame carries ffilled holiday rows).
--  ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Band-break excursion streaks of the ChinaBond yield curves (treasury + credit) — episodes where a curve tenor's yield stays above or below its own trailing percentile band, marking yields historically high or low.
-- tags: debt, 债券, yield streak, 收益率区间段, band break, 破区间, yield high, 收益率偏高, yield low, 收益率偏低, cgb, 国债, credit curve, 信用债, rates, 利率, percentile band, 分位数区间, valuation, 高低评估


CREATE TABLE IF NOT EXISTS analysis.debt_yield_streaks (
    curve               TEXT          NOT NULL,  -- static.debt_classification.code ('cgb' + the 12 credit keys)
    tenor               SMALLINT      NOT NULL,  -- 'bond_tenor' label code (1y=17 .. 30y=29)
    period              INTEGER       NOT NULL,  -- trailing-window observations (252 / 504 / 756 / 1260)
    pct_type            INTEGER       NOT NULL,  -- band tightness pct (1 / 5 / 10 -> [pct, 100-pct] percentiles)
    start_date          DATE          NOT NULL,  -- first out-of-band observation
    end_date            DATE          NOT NULL,  -- last out-of-band observation (the side decider)

    start_value         NUMERIC(8,4)  NOT NULL,  -- the yield (%) on start_date
    end_value           NUMERIC(8,4)  NOT NULL,  -- the yield (%) on end_date
    max_value           NUMERIC(8,4)  NOT NULL,  -- max yield over the span (bridged obs included), %
    min_value           NUMERIC(8,4)  NOT NULL,  -- min yield over the span, %
    band_high           NUMERIC(8,4)  NOT NULL,  -- the END month's band high leg, %
    band_low            NUMERIC(8,4)  NOT NULL,  -- the END month's band low leg, %
    std_dev             NUMERIC(12,6) NOT NULL,  -- population std (ddof=0) of day-over-day yield changes over the span (0.00 single-day)
    day_count           INTEGER       NOT NULL,  -- published observations in [start_date, end_date] (bridged obs included)

    CONSTRAINT pk_debt_yield_streaks PRIMARY KEY (curve, tenor, period, pct_type, start_date, end_date)
);

CREATE INDEX IF NOT EXISTS idx_debt_yield_streaks_series
    ON analysis.debt_yield_streaks (curve, tenor, period, pct_type, start_date);

COMMENT ON TABLE  analysis.debt_yield_streaks IS 'Band-break excursion streaks of the ChinaBond yield curves (treasury cb_1y/5y/10y/30y + the 12 credit curves at the standard tenors they publish of 1y/3y/5y/10y): one row per episode where the yield stays above (yields historically HIGH) or below (LOW) its own month-anchored trailing percentile band — periods 252/504/756/1260 observations x tightness pct 1/5/10, in-band re-entries of up to 5 published observations bridged. The side is NOT stored — derived at query time by comparing end_value against the END month band (band_high/band_low on the row). Built by analysis.debt_analytics (wholesale rebuild on every run — episodes shift); all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.debt_yield_streaks.curve       IS 'The yield series'' curve — static.debt_classification.code: ''cgb'' (treasury, stats.debt_treasury) or a ChinaBond credit-curve key (stats.debt_credit_curve via its classification row).';
COMMENT ON COLUMN analysis.debt_yield_streaks.tenor       IS 'The series'' tenor — the ''bond_tenor'' label code (static.label_dim; ascending maturity 0..31 plus composite mean buckets 32 all / 33 short (<= 1y) / 34 long (> 1y)).';
COMMENT ON COLUMN analysis.debt_yield_streaks.period      IS 'The trailing-band window in published observations (252 / 504 / 756 / 1260 = ~1 / 2 / 3 / 5 interbank years).';
COMMENT ON COLUMN analysis.debt_yield_streaks.pct_type    IS 'The band tightness: the band is [pct_type-th, (100-pct_type)-th] percentile of the trailing window (1 / 5 / 10).';
COMMENT ON COLUMN analysis.debt_yield_streaks.start_date  IS 'First out-of-band published observation of the streak.';
COMMENT ON COLUMN analysis.debt_yield_streaks.end_date    IS 'Last out-of-band published observation of the streak — the row whose own-month band decides the side at query time.';
COMMENT ON COLUMN analysis.debt_yield_streaks.start_value IS 'The yield (%) on start_date.';
COMMENT ON COLUMN analysis.debt_yield_streaks.end_value   IS 'The yield (%) on end_date — compare against band_high / band_low for the side.';
COMMENT ON COLUMN analysis.debt_yield_streaks.max_value   IS 'Max yield over the streak span (bridged in-band observations included), %.';
COMMENT ON COLUMN analysis.debt_yield_streaks.min_value   IS 'Min yield over the streak span (bridged in-band observations included), %.';
COMMENT ON COLUMN analysis.debt_yield_streaks.band_high   IS 'The END month''s band high leg ((100-pct_type)-th trailing percentile at the end month''s anchor), %.';
COMMENT ON COLUMN analysis.debt_yield_streaks.band_low    IS 'The END month''s band low leg (pct_type-th trailing percentile at the end month''s anchor), %.';
COMMENT ON COLUMN analysis.debt_yield_streaks.std_dev     IS 'Population std (ddof=0) of day-over-day yield changes over the span (0.00 for a single-day streak).';
COMMENT ON COLUMN analysis.debt_yield_streaks.day_count   IS 'Published observations in [start_date, end_date] — bridged in-band observations included; the debt curves publish per interbank session, so this is a real-session count.';
