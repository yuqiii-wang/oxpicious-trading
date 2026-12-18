-- ============================================================================
--  Small-Cap Rotation — the large-cap-crowdedness vs 中小盘 rotation study
--  series, one row per trading date.
--
--    Table: analysis.smallcap_rotation
--    PK: (date)
--
--  Serves the Commons "Market Crowdedness" page's 中小盘 (small-cap) mode
--  through GET /api/analysis/market-crowdedness/small-cap: the mode shows
--  the 中小盘 strategy theme's composite performance against BOTH its
--  comparators — the large-cap index 沪深300 and the broad-market index
--  上证指数 — beside the large-cap crowdedness gauge.
--
--  STUDY (2026-12-16, trailing-5y measurement on the rolling gauge):
--    When the large-cap pool (沪深300) is crowded — crowdedness_score_ma5
--    at >= the 80th percentile of its own trailing 1260-row history —
--    capital rotates toward smaller capitalizations: the 中小盘 theme
--    composite beats the LARGE-CAP index over the following weeks
--    (forward theme-vs-large excess after such crowd events +0.25% /
--    +0.42% / +0.53% / +0.97% at 5 / 10 / 20 / 60 rows trailing 5y, win
--    65-68% vs a ~51-54% calm baseline) and its ABSOLUTE fluctuation
--    rises. The response builds with a LAG: a 10-20-row rotation build,
--    not a same-day jump.
--  STUDY (2026-12-17, user-directed "should study small cap vs large cap,
--  and small cap vs broadmarket index"):
--    The rotation is a SIZE rotation, not small-cap alpha over the whole
--    market. Against the broad-market index 上证指数 the same crowd events
--    measure +0.09% / +0.07% / -0.11% / -0.78% (win 23% at 60 rows) and
--    the two daily excess series correlate only 0.62 — genuinely
--    different reads, so BOTH comparators are stored per row and the
--    panel renders them side by side. The rolling spreads diverge too
--    (trailing-5y range vs 沪深300 -9.1..+12.5, vs 上证指数 -7.2..+8.0).
--    The crowd x shock matrix conditions on the LARGE-CAP z (large_z —
--    the gauge pool's own index, where the crowd-conditioned story
--    holds); on the broad-market z the crowd baseline inverts.
--
--  DEFINITION
--    theme composite — the equal-weight mean of the daily returns of the
--    active index members of the 中小盘 strategy theme
--    (stats.sec_classification industry_id='STRAT_MID_SMALL',
--    type='index', is_active, not dummy), resolved at RUN TIME — never a
--    stored code list.
--    comparators — the metric parameters config.LARGE_CAP_CODE (000300
--    沪深300, ALSO the crowd gauge pool: the pool whose crowding drives
--    the rotation is the size baseline) and config.BROADMARKET_CODE
--    (000001 上证指数, the whole market) — pinned in the pipeline config,
--    not a run scope.
--    theme_ret / large_ret / market_ret — the composite's / each
--    comparator's daily close return; rel_ret_<c> = theme_ret - <c>_ret.
--    theme_vol_20 / large_vol_20 / market_vol_20 — the 20-row realized
--    annualized vol (the professional 20-day convention).
--    crowd_large — the gauge pool's crowdedness_score_ma5 from
--    analysis.market_crowdedness (sec_type=index; the online smoothing
--    layer). crowd_large_pct — its trailing percentile rank over the
--    last 1260 pool-date rows (the house 5y lookback cap, >= 60 obs).
--    is_crowd_event — crowd_large_pct >= 0.80.
--    fwd_excess_<c>_5/10/20/60 — the forward cumulative theme-vs-<c>
--    excess over the next h trading rows (curves rebased cumulatively
--    from the series start; the identity is horizon-invariant). NULL
--    until the horizon has realized — the nightly run refreshes the
--    newest rows so the columns mature in place.
--    fwd_<c>_5 / fwd_<c>_20 — the comparator's own forward cumulative
--    close return (the crowd x shock table's absolute leg).
--    spread_<c> — THE GAP BETWEEN THE THEME CURVE AND THE <c> CURVE,
--    ROLLING (2026-12-17, user-directed "the spread should be rolling
--    days not aggregated"): both rebased to 100 at the start of the
--    trailing 120-row window (~6 months, the relative-strength
--    convention) — exp of the trailing log-return sums, x100, in the
--    chart's own units. Two-sided and responsive, NOT the since-start
--    aggregate that only drifts with the era.
--    rot20_<c> — the trailing 20-row cumulated rel_ret_<c> (the
--    rotation-strength metric).
--    large_z / market_z — the comparator day's return as a z-score vs
--    its trailing 250-row (1-year) sigma (min 60 obs): the shock gauges
--    of the crowd x shock study (2026-12-17, user-directed "study on
--    large cap crowdedness and broadmarket significant rise or fall how
--    small cap index would perform"). A day is SIGNIFICANT at |z| >= 2.0
--    — the threshold lives with the bucketing (the shock_crowd view),
--    the stored quantity stays raw. The matrix conditions on large_z.
--
--  ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Daily large-cap-crowdedness vs small-cap rotation study — the 中小盘 theme composite's return, fluctuation and forward excess against the large-cap index (沪深300) and the broad-market index (上证指数), beside the large-cap crowd gauge.
-- tags: small cap, 中小盘, rotation, 大小盘轮动, crowdedness, 拥挤度, excess, 超额收益, volatility, 波动率, large cap, 大盘, broad market, 大盘指数, 上证指数


CREATE TABLE IF NOT EXISTS analysis.smallcap_rotation (
    date            DATE          NOT NULL,  -- trading date
    theme_ret       NUMERIC(12,8),           -- 中小盘 composite daily return (equal-weight member mean)
    theme_vol_20    NUMERIC(10,6),           -- composite 20-row realized ann vol
    theme_n         SMALLINT,                -- composite members contributing that day's return
    large_ret       NUMERIC(12,8),           -- large-cap comparator (沪深300) daily close return
    rel_ret_large   NUMERIC(12,8),           -- theme_ret - large_ret (daily excess vs large cap)
    large_vol_20    NUMERIC(10,6),           -- 沪深300 20-row realized ann vol
    large_z         NUMERIC(10,4),           -- 沪深300 day return z-score vs trailing 250-row sigma (the matrix's shock gauge)
    market_ret      NUMERIC(12,8),           -- broad-market comparator (上证指数) daily close return
    rel_ret_market  NUMERIC(12,8),           -- theme_ret - market_ret (daily excess vs broad market)
    market_vol_20   NUMERIC(10,6),           -- 上证指数 20-row realized ann vol
    market_z        NUMERIC(10,4),           -- 上证指数 day return z-score vs trailing 250-row sigma
    crowd_large     NUMERIC(10,4),           -- gauge pool crowdedness_score_ma5 (analysis.market_crowdedness sec_type=1; pool = 沪深300)
    crowd_large_pct NUMERIC(10,4),           -- crowd_large trailing-1260-row percentile rank (0..1, >= 60 obs)
    is_crowd_event  BOOLEAN,                 -- crowd_large_pct >= 0.80
    fwd_excess_large_5  NUMERIC(12,8),       -- forward cumulative theme-vs-large excess over the next 5 rows
    fwd_excess_large_10 NUMERIC(12,8),       -- ... over the next 10 rows
    fwd_excess_large_20 NUMERIC(12,8),       -- ... over the next 20 rows
    fwd_excess_large_60 NUMERIC(12,8),       -- ... over the next 60 rows
    fwd_excess_market_5  NUMERIC(12,8),      -- forward cumulative theme-vs-market excess over the next 5 rows
    fwd_excess_market_10 NUMERIC(12,8),      -- ... over the next 10 rows
    fwd_excess_market_20 NUMERIC(12,8),      -- ... over the next 20 rows
    fwd_excess_market_60 NUMERIC(12,8),      -- ... over the next 60 rows
    spread_large   NUMERIC(12,4),           -- theme curve - 沪深300 curve, ROLLING gap (trailing 120-row rebase, x100)
    spread_market  NUMERIC(12,4),           -- theme curve - 上证指数 curve, ROLLING gap (trailing 120-row rebase, x100)
    rot20_large    NUMERIC(12,8),           -- trailing 20-row cumulated rel_ret_large (rotation strength)
    rot20_market   NUMERIC(12,8),           -- trailing 20-row cumulated rel_ret_market
    fwd_large_5    NUMERIC(12,8),           -- 沪深300 forward cumulative close return over the next 5 rows
    fwd_large_20   NUMERIC(12,8),           -- ... over the next 20 rows
    fwd_market_5   NUMERIC(12,8),           -- 上证指数 forward cumulative close return over the next 5 rows
    fwd_market_20  NUMERIC(12,8),           -- ... over the next 20 rows
    theme_members   TEXT,                    -- comma-joined member codes that contributed (tooltip evidence)

    CONSTRAINT pk_smallcap_rotation PRIMARY KEY (date)
);

COMMENT ON TABLE  analysis.smallcap_rotation IS 'Daily large-cap-crowdedness vs 中小盘 rotation study series (one row per trading date): the 中小盘 strategy theme composite (equal-weight return of the theme''s active index members, resolved at run time) against TWO comparators — the large-cap index 沪深300 and the broad-market index 上证指数 — daily returns, 20-row realized vols, the large-cap crowd gauge (crowdedness_score_ma5 of the 沪深300 pool) with its trailing-1260-row percentile rank and the >= 0.80 crowd-event flag, and the forward cumulative theme-vs-comparator excess over the next 5/10/20/60 rows per comparator. Study 2026-12-16: after large-cap crowd events the theme beats the LARGE-CAP index (win 65-68%) with rising absolute fluctuation and a 10-20-row build lag. Study 2026-12-17: the rotation is a SIZE rotation — vs the broad-market index the same events invert at long horizons (win 23% at 60 rows), so both comparators are stored. Serves the Market Crowdedness page''s 中小盘 mode via /api/analysis/market-crowdedness/small-cap. Built by analysis.smallcap_rotation; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.smallcap_rotation.date            IS 'Trading date.';
COMMENT ON COLUMN analysis.smallcap_rotation.theme_ret       IS '中小盘 composite daily return: equal-weight mean of the day''s returns of the theme''s active index members (stats.sec_classification industry_id=''STRAT_MID_SMALL'', type=''index'', is_active, not dummy — resolved at run time, members with no bar that day drop out of the mean).';
COMMENT ON COLUMN analysis.smallcap_rotation.theme_vol_20    IS 'The composite''s 20-row realized annualized volatility (the professional 20-day convention) — the fluctuation lens: after crowd events it runs well above calm periods.';
COMMENT ON COLUMN analysis.smallcap_rotation.theme_n         IS 'How many theme members contributed that day''s composite return.';
COMMENT ON COLUMN analysis.smallcap_rotation.large_ret       IS 'Large-cap comparator (沪深300) daily close return — also the crowd gauge''s pool.';
COMMENT ON COLUMN analysis.smallcap_rotation.rel_ret_large   IS 'theme_ret - large_ret — the composite''s daily excess over the large-cap index.';
COMMENT ON COLUMN analysis.smallcap_rotation.large_vol_20    IS '沪深300''s 20-row realized annualized volatility.';
COMMENT ON COLUMN analysis.smallcap_rotation.large_z         IS 'The 沪深300 day return as a z-score vs its trailing 250-row (1-year) sigma (min 60 obs) — the shock gauge the crowd x shock matrix conditions on (the gauge pool''s own index; the measured crowd-conditioned story holds here). A day is SIGNIFICANT at |z| >= 2.0, the threshold living with the bucketing (the shock_crowd view). NULL below the 60-obs warm-up.';
COMMENT ON COLUMN analysis.smallcap_rotation.market_ret      IS 'Broad-market comparator (上证指数) daily close return — the whole-market read the size rotation is distinguished from (2026-12-17 study: vs the whole market the crowd-event excess inverts at long horizons).';
COMMENT ON COLUMN analysis.smallcap_rotation.rel_ret_market  IS 'theme_ret - market_ret — the composite''s daily excess over the broad-market index.';
COMMENT ON COLUMN analysis.smallcap_rotation.market_vol_20   IS '上证指数''s 20-row realized annualized volatility.';
COMMENT ON COLUMN analysis.smallcap_rotation.market_z        IS 'The 上证指数 day return as a z-score vs its trailing 250-row (1-year) sigma (min 60 obs) — the broad-market shock gauge (stored raw; the crowd-conditioned matrix story inverts on it — see large_z).';
COMMENT ON COLUMN analysis.smallcap_rotation.crowd_large     IS 'The large-cap crowd gauge: the 沪深300 pool''s crowdedness_score_ma5 from analysis.market_crowdedness (sec_type=1, the online smoothing layer). NULL on dates without a defined crowdedness row.';
COMMENT ON COLUMN analysis.smallcap_rotation.crowd_large_pct IS 'crowd_large''s trailing percentile rank over the last 1260 pool-date rows (the house 5y lookback cap; >= 60 obs else NULL) — how crowded the large-cap pool is vs its own history, 0..1.';
COMMENT ON COLUMN analysis.smallcap_rotation.is_crowd_event  IS 'crowd_large_pct >= 0.80 — a large-cap crowd event (the rotation trigger in the 2026-12-16 study).';
COMMENT ON COLUMN analysis.smallcap_rotation.fwd_excess_large_5  IS 'Forward cumulative theme-vs-large excess over the next 5 trading rows; NULL until realized. After crowd events the study measures +0.25% mean trailing 5y (win 68%).';
COMMENT ON COLUMN analysis.smallcap_rotation.fwd_excess_large_10 IS 'Forward cumulative theme-vs-large excess over the next 10 trading rows; NULL until realized (+0.42% mean after events, win 67%).';
COMMENT ON COLUMN analysis.smallcap_rotation.fwd_excess_large_20 IS 'Forward cumulative theme-vs-large excess over the next 20 trading rows; NULL until realized (+0.53% mean after events, win 65% — the rotation build plateau).';
COMMENT ON COLUMN analysis.smallcap_rotation.fwd_excess_large_60 IS 'Forward cumulative theme-vs-large excess over the next 60 trading rows; NULL until realized (+0.97% mean after events, win 65%).';
COMMENT ON COLUMN analysis.smallcap_rotation.fwd_excess_market_5  IS 'Forward cumulative theme-vs-market excess over the next 5 trading rows; NULL until realized (+0.09% after events, win 58% — the size rotation reads far weaker vs the whole market).';
COMMENT ON COLUMN analysis.smallcap_rotation.fwd_excess_market_10 IS 'Forward cumulative theme-vs-market excess over the next 10 trading rows; NULL until realized (+0.07% after events, win 54%).';
COMMENT ON COLUMN analysis.smallcap_rotation.fwd_excess_market_20 IS 'Forward cumulative theme-vs-market excess over the next 20 trading rows; NULL until realized (-0.11% after events, win 51%).';
COMMENT ON COLUMN analysis.smallcap_rotation.fwd_excess_market_60 IS 'Forward cumulative theme-vs-market excess over the next 60 trading rows; NULL until realized (-0.78% after events, win 23% — the INVERSION that pins the rotation as a size story, not market alpha).';
COMMENT ON COLUMN analysis.smallcap_rotation.spread_large  IS 'THE GAP BETWEEN THE THEME CURVE AND THE 沪深300 CURVE, ROLLING (2026-12-17 user-directed "the spread should be rolling days not aggregated"): both rebased to 100 at the start of the trailing 120-row window — exp of the trailing log-return sums, x100, in the chart''s own units. Two-sided and responsive (5y range -9.1..+12.5), not the since-start aggregate.';
COMMENT ON COLUMN analysis.smallcap_rotation.spread_market IS 'THE GAP BETWEEN THE THEME CURVE AND THE 上证指数 CURVE, ROLLING (the same construction as spread_large; 5y range -7.2..+8.0).';
COMMENT ON COLUMN analysis.smallcap_rotation.rot20_large   IS 'The trailing 20-row cumulated rel_ret_large (the rotation-strength metric vs the large-cap index).';
COMMENT ON COLUMN analysis.smallcap_rotation.rot20_market  IS 'The trailing 20-row cumulated rel_ret_market (the rotation-strength metric vs the broad-market index).';
COMMENT ON COLUMN analysis.smallcap_rotation.fwd_large_5   IS '沪深300''s forward cumulative close return over the next 5 trading rows; NULL until realized (the crowd x shock table''s large-cap absolute leg).';
COMMENT ON COLUMN analysis.smallcap_rotation.fwd_large_20  IS '沪深300''s forward cumulative close return over the next 20 trading rows; NULL until realized.';
COMMENT ON COLUMN analysis.smallcap_rotation.fwd_market_5  IS '上证指数''s forward cumulative close return over the next 5 trading rows; NULL until realized (the crowd x shock table''s broad-market absolute leg).';
COMMENT ON COLUMN analysis.smallcap_rotation.fwd_market_20 IS '上证指数''s forward cumulative close return over the next 20 trading rows; NULL until realized.';
COMMENT ON COLUMN analysis.smallcap_rotation.theme_members   IS 'Comma-joined codes of the contributing members (tooltip evidence; the membership resolves at run time and can change as classifications move).';
