-- ============================================================================
--  Debt Roof/Floor Trendlines — LINES (支撑压力趋势线) — one row per
--  ChinaBond yield series per published session per window: the series'
--  structural roof/floor ANCHOR LINES — the MA-Spread anchor-lines
--  semantics (analysis.mov_ave_spreads_roof_and_floor_lines) on the
--  yield-streaks registry — PLUS the SHORT-TERM SIGNAL RULE columns
--  (period-invariant: one value per series per session, repeated onto
--  every window row exactly like yield_pct). A YIELD has no intraday
--  range, so every anchor value and slope is a YIELD level (%): the
--  ROOF is the window's resistance on the YIELD (a yield pressing its
--  roof = rates stretched HIGH = the bond at its year-LOW price — the
--  debt BUY polarity), the FLOOR the mirror.
--
--    Table: analysis.debt_roof_floor_lines
--    PK: (curve, tenor, date, period) — unpartitioned (43 series x ~250
--    sessions/year x 6 windows; the debt-market card set precedent)
--
--  POPULATION
--    analysis.debt_analytics (Python module, steps/roof_floor.py — the
--    mov_ave_spread anchor kernel + the short-term signal rule on the
--    shared yield-series registry).
--    ALL INSERTs in Python. Point-in-time rows — a row only reads
--    observations up to its own date (the strictly-causal window rule
--    [max(0, i-period+1), i] in published sessions). The default run
--    maintains the table by missing date (the per-date debt-table
--    writer path); --force truncates + regenerates.
--
--  SERIES UNIVERSE / WINDOWS
--    EVERY published tenor (2026-12-01, user-directed — the UI's tenor
--    pick moved into the classification nav as the next-level filter,
--    so the registry derives its ladder from the sources, never a
--    pinned list): curve = static.debt_classification.code — the
--    treasury curve ('cgb', stats.debt_treasury cb_1y … cb_30y) plus
--    the 12 ChinaBond CREDIT curves at every (curve, tenor) pair
--    stats.debt_credit_curve publishes (NCD's 6m / 9m included).
--    tenor = the 'bond_tenor' label code. period ∈ {60, 120, 252, 504,
--    756, 1260} published sessions (the 20d is not a roof/floor window
--    — its top + 2nd anchors nearly coincide, degenerating the lines).
--    Rows start at a series' FIRST published session: PARTIAL windows
--    are legitimate anchor levels — the UI captions a partial window's
--    true length. (The former stand-alone analysis.debt_short_term_
--    movements table folded in here 2026-12-01 — the roof/floor stack
--    covers the yield + its trailing envelope, so the rule columns ride
--    these rows; the rule legs are NULL until their windows warm up.)
--
--  COLUMN DEFINITIONS (point-in-time; ties → earliest session)
--    high_over_period / low_over_period = the window 1st half's
--                    extreme yield (the 1st anchor; the window
--                    [date-period+1, date] cut at h = L // 2).
--    high_2nd_over_period / low_2nd_over_period = the extreme yield
--                    searched from `gap` sessions after the 1st anchor
--                    (gap = ceil(0.20*period), a 20-session floor for
--                    period >= 60) — the 2nd anchor, NULL when the 1st
--                    anchor is too close to the window end.
--    *_date_over_period = the anchors' sessions.
--    *_line_slope_over_period = (2nd − 1st anchor) / (their session
--                    distance), yield units per session — the drawn
--                    trendline's slope; NULL without both anchors.
--    change_since_last_high / low = yield minus the side's LAST anchor
--                    value (the 2nd whenever present, else the 1st);
--    days_since_last_high / low = the session distance to it.
--    range_pos_252 = (yield − min252) / (max252 − min252) over the
--                    TRAILING 252 published observations (incl. today):
--                    0 = at the trailing-year LOW, 1 = at the trailing-
--                    year HIGH (the attach_yield_level position
--                    vocabulary). NULL on a degenerate flat window.
--    dist_high_252_bp / dist_low_252_bp = (max252 − yield) / (yield −
--                    min252) in bp — 0 means the yield IS the extreme.
--    yrsi_<w>       = Wilder RSI(w) of the YIELD LEVEL, w ∈ {30, 25, 6}
--                    (the analysis.trends kernel — the mov_rsi
--                    contract; the debt-specific windows 30 primary /
--                    25 secondary, not the equity grid; 6 added
--                    2026-12-02, user-directed "rsi 6 should also be
--                    present").
--    yrsi_bar_<w>   = the RSI's trailing-252-row 98th-pct bar SHIFTED
--                    one row (min 120 — point-in-time, no look-ahead).
--    recent_high_<w> = 1 = yrsi_<w> >= yrsi_bar_<w> (the yield
--                    RECENTLY HIGH — BUY the bond), 0 = otherwise
--                    (SELL); 0 before the bar warms up.
--    DETERMINATION LATTICE (2026-12-02, user-directed "debt signal
--                    should check from analysis debt data rather than
--                    ad-hoc computation from somewhere else"): per
--                    (window w x rank tail p ∈ {2, 5}) the shifted
--                    top/bottom bars yrsi_bar_h{p}_<w> / yrsi_bar_l{p}_<w>,
--                    the states recent_high{p}_<w> / recent_low{p}_<w>
--                    (1 = the RSI at/over its top bar / at/under its
--                    bottom bar) and their 0→1 entry edges
--                    recent_high_ent{p}_<w> / recent_low_ent{p}_<w> —
--                    the vocabulary the hedge_pairs debt rules READ
--                    from these rows (the analysis layer owns the
--                    computation).
--  ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Structural roof/floor anchor lines plus the short-term signal rule of the ChinaBond yield series (treasury + credit) — per series per session per window (60-1260 published sessions), the window's top + 2nd yield highs (the roof trendline's two points, with its slope) and the mirror lows (the floor), the move and session distance from each side's last anchor, and the period-invariant rule columns: the yield's position between its trailing-year low and high, the bp distance to each extreme, and the recent-high determination lattice per Wilder RSI window (30 primary / 25 secondary / 6 fastest / 60 and 90 the long windows, over shifted rank-bar tails 2%/5% both sides — the bars, the recently-high/low states and their entry edges the hedge_pairs debt rules read — recently high = buy the bond, otherwise sell), plus the MA trend block (the yield's SMA at the debt-sized windows 20/60/120 with its above/below state and cross edges, and the debt-sized alignment chain y>ma20>ma60>ma120's 0..3 leg score with the full-stack entry/exit edges — the stack break = the studied bond-buy timing stat); every level is a YIELD level (a yield roof = rates stretched high = the bond at its year-low price).
-- tags: debt, 债券, roof, 压力位, floor, 支撑位, trendline, 趋势线, support, resistance, anchor, 锚点, yield, 收益率, cgb, 国债, credit curve, 信用债, donchian, channel, 通道, rates, 利率, bond tenor, 期限, range position, 区间位置, yield high, 收益率高位, yield low, 收益率低位, recent high, 近期高位, recent low, 近期低位, wilder rsi, rsi6, signal rule, 信号规则, short term, 短期, moving average, 均线, ma trend, 均线趋势, alignment, 排列

CREATE TABLE IF NOT EXISTS analysis.debt_roof_floor_lines (
    curve               TEXT          NOT NULL,  -- static.debt_classification.code ('cgb' + the 12 credit keys)
    tenor               SMALLINT      NOT NULL,  -- 'bond_tenor' label code (1y=17 .. 10y=26)
    date                DATE          NOT NULL,  -- the published interbank session
    period              INTEGER       NOT NULL,  -- the window in published sessions {60, 120, 252, 504, 756, 1260}

    yield_pct           NUMERIC(8,4)  NOT NULL,  -- the yield (%) on date (the level every anchor reads against)
    high_over_period    NUMERIC(8,4),            -- the window's 1st-half extreme yield (the roof line's 1st anchor)
    high_date_over_period DATE,                  -- the 1st high anchor's session
    low_over_period     NUMERIC(8,4),            -- the mirror 1st low anchor (the floor line's 1st anchor)
    low_date_over_period  DATE,
    high_2nd_over_period  NUMERIC(8,4),          -- the roof line's 2nd anchor (>= gap sessions after the 1st; NULL when too close to the window end)
    high_2nd_date_over_period DATE,
    low_2nd_over_period   NUMERIC(8,4),
    low_2nd_date_over_period  DATE,
    high_line_slope_over_period NUMERIC(10,6),    -- the roof line's slope, yield units per session (NULL without both anchors)
    low_line_slope_over_period  NUMERIC(10,6),

    change_since_last_high NUMERIC(10,4),        -- yield − the LAST high anchor's value (2nd whenever present)
    days_since_last_high   SMALLINT,             -- sessions between date and that anchor
    change_since_last_low  NUMERIC(10,4),
    days_since_last_low    SMALLINT,

    -- The SHORT-TERM SIGNAL RULE (period-invariant — repeated per
    -- window row exactly like yield_pct; the 短期高低位 rule substrate
    -- since 2026-12-01, when the former stand-alone
    -- analysis.debt_short_term_movements table folded in here).
    range_pos_252       NUMERIC(8,4),            -- (y - min252)/(max252 - min252): 0 = the trailing-year low, 1 = the high; NULL on a flat window
    dist_high_252_bp    NUMERIC(10,2),           -- (max252 - y) in bp — 0 = the yield IS the trailing-year high
    dist_low_252_bp     NUMERIC(10,2),           -- (y - min252) in bp — 0 = the yield IS the trailing-year low
    yrsi_30             NUMERIC(8,4),            -- Wilder RSI(30) of the yield level (the analysis.trends kernel, the mov_rsi contract; the rule's PRIMARY window)
    yrsi_bar_30         NUMERIC(8,4),            -- the RSI(30)'s trailing-252-row 98th-pct bar SHIFTED one row (min 120 — point-in-time, no look-ahead)
    recent_high_30      SMALLINT,                -- 1 = yrsi_30 >= yrsi_bar_30 (the yield RECENTLY HIGH — BUY the bond), 0 = otherwise (SELL); 0 before the bar warms up
    yrsi_bar_h2_30      NUMERIC(8,4),            -- the RSI(30)'s shifted top-2% bar (the lattice's high side at tail 2 — the determination vocabulary the hedge_pairs debt rules read)
    yrsi_bar_l2_30      NUMERIC(8,4),            -- the RSI(30)'s shifted bottom-2% bar (the low side at tail 2)
    recent_high2_30     SMALLINT,                -- 1 = yrsi_30 >= yrsi_bar_h2_30 (recently high), 0 = otherwise; 0 before the bars warm up
    recent_low2_30      SMALLINT,                -- 1 = yrsi_30 <= yrsi_bar_l2_30 (recently LOW — the yield at its year-HIGH price), 0 = otherwise
    recent_high_ent2_30 SMALLINT,                -- the recent_high2_30 state's 0→1 entry edge (the wash anchor class)
    recent_low_ent2_30  SMALLINT,                -- the recent_low2_30 state's 0→1 entry edge (the blow-off anchor class)
    yrsi_bar_h5_30      NUMERIC(8,4),            -- the RSI(30)'s shifted top-5% bar (the lattice's high side at tail 5)
    yrsi_bar_l5_30      NUMERIC(8,4),            -- the RSI(30)'s shifted bottom-5% bar
    recent_high5_30     SMALLINT,                -- 1 = yrsi_30 >= yrsi_bar_h5_30, 0 = otherwise
    recent_low5_30      SMALLINT,                -- 1 = yrsi_30 <= yrsi_bar_l5_30, 0 = otherwise
    recent_high_ent5_30 SMALLINT,                -- the recent_high5_30 state's 0→1 entry edge
    recent_low_ent5_30  SMALLINT,                -- the recent_low5_30 state's 0→1 entry edge
    yrsi_25             NUMERIC(8,4),            -- Wilder RSI(25) of the yield level (the rule's SECONDARY window)
    yrsi_bar_25         NUMERIC(8,4),            -- the RSI(25)'s shifted top-2% bar (the mirror rule)
    recent_high_25      SMALLINT,                -- 1 = yrsi_25 >= yrsi_bar_25, 0 = otherwise; 0 before the bar warms up
    yrsi_bar_h2_25      NUMERIC(8,4),            -- the RSI(25)'s shifted top-2% bar (the lattice)
    yrsi_bar_l2_25      NUMERIC(8,4),            -- the RSI(25)'s shifted bottom-2% bar
    recent_high2_25     SMALLINT,                -- 1 = yrsi_25 >= yrsi_bar_h2_25, 0 = otherwise
    recent_low2_25      SMALLINT,                -- 1 = yrsi_25 <= yrsi_bar_l2_25, 0 = otherwise
    recent_high_ent2_25 SMALLINT,                -- the recent_high2_25 state's 0→1 entry edge
    recent_low_ent2_25  SMALLINT,                -- the recent_low2_25 state's 0→1 entry edge
    yrsi_bar_h5_25      NUMERIC(8,4),            -- the RSI(25)'s shifted top-5% bar (the lattice)
    yrsi_bar_l5_25      NUMERIC(8,4),            -- the RSI(25)'s shifted bottom-5% bar
    recent_high5_25     SMALLINT,                -- 1 = yrsi_25 >= yrsi_bar_h5_25, 0 = otherwise
    recent_low5_25      SMALLINT,                -- 1 = yrsi_25 <= yrsi_bar_l5_25, 0 = otherwise
    recent_high_ent5_25 SMALLINT,                -- the recent_high5_25 state's 0→1 entry edge
    recent_low_ent5_25  SMALLINT,                -- the recent_low5_25 state's 0→1 entry edge
    yrsi_6              NUMERIC(8,4),            -- Wilder RSI(6) of the yield level (the lattice's FASTEST window — 2026-12-02, user-directed "rsi 6 should also be present")
    yrsi_bar_6          NUMERIC(8,4),            -- the RSI(6)'s shifted top-2% bar
    recent_high_6       SMALLINT,                -- 1 = yrsi_6 >= yrsi_bar_6, 0 = otherwise; 0 before the bar warms up
    yrsi_bar_h2_6       NUMERIC(8,4),            -- the RSI(6)'s shifted top-2% bar (the lattice)
    yrsi_bar_l2_6       NUMERIC(8,4),            -- the RSI(6)'s shifted bottom-2% bar
    recent_high2_6      SMALLINT,                -- 1 = yrsi_6 >= yrsi_bar_h2_6, 0 = otherwise
    recent_low2_6       SMALLINT,                -- 1 = yrsi_6 <= yrsi_bar_l2_6, 0 = otherwise
    recent_high_ent2_6  SMALLINT,                -- the recent_high2_6 state's 0→1 entry edge
    recent_low_ent2_6   SMALLINT,                -- the recent_low2_6 state's 0→1 entry edge
    yrsi_bar_h5_6       NUMERIC(8,4),            -- the RSI(6)'s shifted top-5% bar (the lattice)
    yrsi_bar_l5_6       NUMERIC(8,4),            -- the RSI(6)'s shifted bottom-5% bar
    recent_high5_6      SMALLINT,                -- 1 = yrsi_6 >= yrsi_bar_h5_6, 0 = otherwise
    recent_low5_6       SMALLINT,                -- 1 = yrsi_6 <= yrsi_bar_l5_6, 0 = otherwise
    recent_high_ent5_6  SMALLINT,                -- the recent_high5_6 state's 0→1 entry edge
    recent_low_ent5_6   SMALLINT,                -- the recent_low5_6 state's 0→1 entry edge
    -- The LONG RSI windows (2026-12-16, user-directed "study ma spread
    -- stats audit such as rsi and trend etc … re-adjust the time … for
    -- debt is less volatile" — the debt-window study
    -- temp_scripts/debt_stm_stats_study_2026-12-16.py: the recent-high
    -- entries at RSI(60)/(90) measure +13.3/+15.6 bp above carry on
    -- credit >=1Y, hit 73-75%, vs the equity grid's +7.6-8.4 — the long
    -- windows carry the debt edge; same triple + lattice shape).
    yrsi_60             NUMERIC(8,4),            -- Wilder RSI(60) of the yield level (the study's LONG window — the debt edge)
    yrsi_bar_60         NUMERIC(8,4),            -- the RSI(60)'s shifted top-2% bar
    recent_high_60      SMALLINT,                -- 1 = yrsi_60 >= yrsi_bar_60, 0 = otherwise; 0 before the bar warms up
    yrsi_bar_h2_60      NUMERIC(8,4),
    yrsi_bar_l2_60      NUMERIC(8,4),
    recent_high2_60     SMALLINT,
    recent_low2_60      SMALLINT,
    recent_high_ent2_60 SMALLINT,
    recent_low_ent2_60  SMALLINT,
    yrsi_bar_h5_60      NUMERIC(8,4),
    yrsi_bar_l5_60      NUMERIC(8,4),
    recent_high5_60     SMALLINT,
    recent_low5_60      SMALLINT,
    recent_high_ent5_60 SMALLINT,
    recent_low_ent5_60  SMALLINT,
    yrsi_90             NUMERIC(8,4),            -- Wilder RSI(90) of the yield level (the study's LONGEST window)
    yrsi_bar_90         NUMERIC(8,4),            -- the RSI(90)'s shifted top-2% bar
    recent_high_90      SMALLINT,                -- 1 = yrsi_90 >= yrsi_bar_90, 0 = otherwise; 0 before the bar warms up
    yrsi_bar_h2_90      NUMERIC(8,4),
    yrsi_bar_l2_90      NUMERIC(8,4),
    recent_high2_90     SMALLINT,
    recent_low2_90      SMALLINT,
    recent_high_ent2_90 SMALLINT,
    recent_low_ent2_90  SMALLINT,
    yrsi_bar_h5_90      NUMERIC(8,4),
    yrsi_bar_l5_90      NUMERIC(8,4),
    recent_high5_90     SMALLINT,
    recent_low5_90      SMALLINT,
    recent_high_ent5_90 SMALLINT,
    recent_low_ent5_90  SMALLINT,
    -- The MA TREND block (2026-12-16, the same study — "for debt ma20
    -- can be more useful than ma5 for debt is less volatile"): the
    -- yield's SMA at the DEBT-SIZED windows 20/60/120 with its
    -- above/below state + cross edges, and the DEBT-SIZED ALIGNMENT
    -- CHAIN y>ma20>ma60>ma120 (the study's winning chain vs the equity
    -- chain y>ma5>ma20>ma60): the 0..3 leg score and the full-stack
    -- entry/exit edges (the stack BREAK on credit >=1Y measured +24.1 bp
    -- hit 86.3% t 27.7 7/7 positive years; the score-0 bear mirror is a
    -- definitional gauge).
    yma_20              NUMERIC(8,4),            -- the yield's SMA(20) (min_periods 20; NULL in the warm-up)
    yma_state_20        SMALLINT,                -- 1 = yield >= SMA(20) (the rising-yield arrangement), 0 = below; 0 in the warm-up
    yma_cross_up_20     SMALLINT,                -- the state's 0→1 edge via a cross UP (both sessions' SMA known)
    yma_cross_dn_20     SMALLINT,                -- the cross-DOWN edge
    yma_60              NUMERIC(8,4),
    yma_state_60        SMALLINT,
    yma_cross_up_60     SMALLINT,
    yma_cross_dn_60     SMALLINT,
    yma_120             NUMERIC(8,4),
    yma_state_120       SMALLINT,
    yma_cross_up_120    SMALLINT,
    yma_cross_dn_120    SMALLINT,
    ma_align_score      NUMERIC(8,4),            -- the chain's positive legs 0..3 (y>ma20, ma20>ma60, ma60>ma120); NULL until every leg warms — 0 IS a meaningful score
    ma_stack_ent        SMALLINT,                -- the score's 0→1 edge INTO 3 (the full bull-yield stack forms)
    ma_stack_exit       SMALLINT,                -- the score's exit from 3 (the studied stack BREAK — the yield spike ending)
    ma_bear_stack_ent   SMALLINT,                -- the score-0 mirror's entry (the full falling-yield arrangement forms)
    ma_bear_stack_exit  SMALLINT,                -- the score-0 mirror's exit

    CONSTRAINT pk_debt_roof_floor_lines PRIMARY KEY (curve, tenor, date, period)
);

CREATE INDEX IF NOT EXISTS idx_debt_roof_floor_lines_series
    ON analysis.debt_roof_floor_lines (curve, tenor, date, period);

COMMENT ON TABLE  analysis.debt_roof_floor_lines IS 'Structural roof/floor anchor lines + the short-term signal rule of the ChinaBond yield series (the treasury curve at every bond tenor cb_1y..cb_30y + the 12 credit curves at every (curve, tenor) pair the source publishes — the registry derives its ladder from the sources, never a pinned list): per series per published session per window period in {60, 120, 252, 504, 756, 1260}, the window''s top + 2nd yield highs (the roof trendline''s two points) and mirror lows (the floor), each line''s per-session slope, and the move/session distance from each side''s LAST anchor — plus the PERIOD-INVARIANT rule columns (repeated per window row like yield_pct): the trailing-252 range position and bp extreme distances, the recent-high determination per Wilder RSI window (30 primary / 25 secondary / 6 fastest / 60 + 90 the long windows of the 2026-12-16 debt-window study) — the legacy triple (the yield-RSI, its shifted top-2% bar, the recent-high state: recently high = BUY the bond, otherwise SELL) plus the determination lattice per (window x rank tail 2%/5%): the shifted top/bottom bars both sides, the recently-high/low states and their 0→1 entry edges — the vocabulary the hedge_pairs debt rules read from these rows (the analysis layer owns the computation) — and the MA TREND block (the same 2026-12-16 study, user-directed "for debt ma20 can be more useful than ma5 for debt is less volatile"): the yield''s SMA at 20/60/120 with its above/below state + cross edges, and the debt-sized alignment chain y>ma20>ma60>ma120''s 0..3 score with the full-stack entry/exit edges (the stack break measured +24.1 bp hit 86% on credit >=1Y, 7/7 years). A yield has no intraday range — every level is a YIELD level (%); the roof is resistance on the YIELD (rates stretched high = the bond at its year-low price). Half-split 1st anchors + constructive-gap 2nd anchors (the mov_ave_spreads_roof_and_floor_lines rule: 1st = the window 1st half''s extreme yield, 2nd searched from gap = ceil(0.20*period) sessions later with a 20-session floor, ties earliest; slope NULL when the anchors do not determine a line). Point-in-time rows maintained by missing date; rows start at a series'' FIRST published session (partial windows are legitimate — the UI captions the true length; the rule columns NULL until their windows warm up). Built by analysis.debt_analytics; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.curve               IS 'The yield series'' curve — static.debt_classification.code: ''cgb'' (treasury, stats.debt_treasury) or a ChinaBond credit-curve key (stats.debt_credit_curve via its classification row).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.tenor               IS 'The series'' tenor — the ''bond_tenor'' label code (static.label_dim; ascending maturity 0..31 plus composite mean buckets 32 all / 33 short (<= 1y) / 34 long (> 1y)).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.date                IS 'The published interbank session (the debt curves publish per real session — incl. make-up weekend sessions).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.period              IS 'The rolling window in published sessions: one of {60, 120, 252, 504, 756, 1260} (the 20d is not a roof/floor window).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yield_pct           IS 'The yield (%) on date — the reference level.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.high_over_period    IS 'The window''s 1st-half extreme yield — the roof line''s 1st anchor (ties → earliest session); NULL when the half holds no yield.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.high_date_over_period IS 'The 1st high anchor''s session.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.low_over_period     IS 'The mirror 1st low anchor — the floor line''s 1st anchor.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.low_date_over_period  IS 'The 1st low anchor''s session.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.high_2nd_over_period  IS 'The roof line''s 2nd anchor: the extreme yield searched from gap = ceil(0.20*period) sessions after the 1st anchor (20-session floor for period >= 60); NULL when the 1st anchor is too close to the window end.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.high_2nd_date_over_period IS 'The 2nd high anchor''s session.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.low_2nd_over_period   IS 'The floor line''s 2nd low anchor (the mirror rule).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.low_2nd_date_over_period  IS 'The 2nd low anchor''s session.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.high_line_slope_over_period IS 'The roof line''s slope through both anchors, yield units per session ((2nd − 1st) / (their session distance)); NULL when either anchor is absent.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.low_line_slope_over_period  IS 'The floor line''s slope (the mirror).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.change_since_last_high IS 'Yield minus the LAST high anchor''s value (the 2nd whenever present, else the 1st); negative = the yield sits below the roof anchor.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.days_since_last_high  IS 'Published sessions between date and that last high anchor.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.change_since_last_low  IS 'Yield minus the LAST low anchor''s value; positive = the yield sits above the floor anchor.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.days_since_last_low   IS 'Published sessions between date and that last low anchor.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.range_pos_252         IS 'PERIOD-INVARIANT — the yield''s position inside its trailing 252 published observations'' range (incl. today): 0 = at the trailing-year LOW, 1 = at the trailing-year HIGH; NULL on a degenerate flat window (the curve rule''s BUY zone reads >= 1/3 — the upper two-thirds).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.dist_high_252_bp      IS 'PERIOD-INVARIANT — distance to the trailing-252-observation high in bp (max252 − yield) — 0 means the yield IS the extreme.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.dist_low_252_bp       IS 'PERIOD-INVARIANT — distance from the trailing-252-observation low in bp (yield − min252) — 0 means the yield IS the extreme.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_30               IS 'PERIOD-INVARIANT — Wilder RSI(30) of the YIELD LEVEL per session, the rule''s PRIMARY window (the analysis.trends kernel — the mov_rsi contract: ewm alpha=1/30, adjust=False, ignore_na=True, on the series'' own published rows).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_30           IS 'PERIOD-INVARIANT — the RSI(30)''s own trailing-252-row 98th-percentile bar SHIFTED one row (min 120 non-NaN) — the point-in-time top-2% bar, no look-ahead (the hedge_pairs debt rules'' HP_DEBT_RSI_* primary parameters).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high_30        IS 'PERIOD-INVARIANT — the SHORT-TERM SIGNAL RULE''s primary state: 1 = the RSI(30) reads its top-2% bar (the yield RECENTLY HIGH = the bond at its year-LOW price — BUY the bond), 0 = otherwise (SELL); the buy ENTRY is the 0→1 edge, the sell EXIT the 1→0 edge. 0 before the bar warms up.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_25               IS 'PERIOD-INVARIANT — Wilder RSI(25) of the YIELD LEVEL per session, the rule''s SECONDARY window (the hedge_pairs HP_DEBT_RSI_WINDOWS secondary; the mirror kernel contract).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_25           IS 'PERIOD-INVARIANT — the RSI(25)''s shifted trailing-252-row 98th-percentile bar (the mirror rule).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high_25        IS 'PERIOD-INVARIANT — the RSI(25)''s recent-high state (the mirror of recent_high_30). 0 before the bar warms up.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_h2_30        IS 'PERIOD-INVARIANT — the DETERMINATION LATTICE: the RSI(30)''s shifted trailing-252-row top-2% bar (the high side at rank tail 2 — the same bar yrsi_bar_30 carries, stored under the lattice''s systematic name the hedge_pairs debt rules map to ybar_h2_w30).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_l2_30        IS 'PERIOD-INVARIANT — the lattice: the RSI(30)''s shifted trailing-252-row bottom-2% bar (the low side at tail 2 — mapped to ybar_l2_w30).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high2_30       IS 'PERIOD-INVARIANT — the lattice: 1 = the RSI(30) at/over its top-2% bar (recently HIGH = the bond at its year-LOW price — the buy polarity), 0 = otherwise; 0 before the bars warm up (mapped to yhi2_w30).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low2_30        IS 'PERIOD-INVARIANT — the lattice: 1 = the RSI(30) at/under its bottom-2% bar (recently LOW = the yield at its year-HIGH price), 0 = otherwise (mapped to ylo2_w30).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high_ent2_30   IS 'PERIOD-INVARIANT — the lattice: the recent_high2_30 state''s 0→1 ENTRY edge (the anchor-signal class the hedge_pairs wash reads as yhie2_w30).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low_ent2_30    IS 'PERIOD-INVARIANT — the lattice: the recent_low2_30 state''s 0→1 entry edge (the blow-off mirror''s anchor class, read as yloe2_w30).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_h5_30        IS 'PERIOD-INVARIANT — the lattice: the RSI(30)''s shifted trailing-252-row top-5% bar (the high side at rank tail 5 — mapped to ybar_h5_w30).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_l5_30        IS 'PERIOD-INVARIANT — the lattice: the RSI(30)''s shifted trailing-252-row bottom-5% bar (mapped to ybar_l5_w30).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high5_30       IS 'PERIOD-INVARIANT — the lattice: 1 = the RSI(30) at/over its top-5% bar, 0 = otherwise (mapped to yhi5_w30).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low5_30        IS 'PERIOD-INVARIANT — the lattice: 1 = the RSI(30) at/under its bottom-5% bar, 0 = otherwise (mapped to ylo5_w30).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high_ent5_30   IS 'PERIOD-INVARIANT — the lattice: the recent_high5_30 state''s 0→1 entry edge (read as yhie5_w30).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low_ent5_30    IS 'PERIOD-INVARIANT — the lattice: the recent_low5_30 state''s 0→1 entry edge (read as yloe5_w30).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_h2_25        IS 'PERIOD-INVARIANT — the lattice: the RSI(25)''s shifted trailing-252-row top-2% bar (mapped to ybar_h2_w25).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_l2_25        IS 'PERIOD-INVARIANT — the lattice: the RSI(25)''s shifted trailing-252-row bottom-2% bar (mapped to ybar_l2_w25).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high2_25       IS 'PERIOD-INVARIANT — the lattice: 1 = the RSI(25) at/over its top-2% bar, 0 = otherwise (mapped to yhi2_w25).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low2_25        IS 'PERIOD-INVARIANT — the lattice: 1 = the RSI(25) at/under its bottom-2% bar, 0 = otherwise (mapped to ylo2_w25).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high_ent2_25   IS 'PERIOD-INVARIANT — the lattice: the recent_high2_25 state''s 0→1 entry edge (read as yhie2_w25).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low_ent2_25    IS 'PERIOD-INVARIANT — the lattice: the recent_low2_25 state''s 0→1 entry edge (read as yloe2_w25).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_h5_25        IS 'PERIOD-INVARIANT — the lattice: the RSI(25)''s shifted trailing-252-row top-5% bar (mapped to ybar_h5_w25).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_l5_25        IS 'PERIOD-INVARIANT — the lattice: the RSI(25)''s shifted trailing-252-row bottom-5% bar (mapped to ybar_l5_w25).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high5_25       IS 'PERIOD-INVARIANT — the lattice: 1 = the RSI(25) at/over its top-5% bar, 0 = otherwise (mapped to yhi5_w25).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low5_25        IS 'PERIOD-INVARIANT — the lattice: 1 = the RSI(25) at/under its bottom-5% bar, 0 = otherwise (mapped to ylo5_w25).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high_ent5_25   IS 'PERIOD-INVARIANT — the lattice: the recent_high5_25 state''s 0→1 entry edge (read as yhie5_w25).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low_ent5_25    IS 'PERIOD-INVARIANT — the lattice: the recent_low5_25 state''s 0→1 entry edge (read as yloe5_w25).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_6                IS 'PERIOD-INVARIANT — Wilder RSI(6) of the YIELD LEVEL per session, the lattice''s FASTEST window (2026-12-02, user-directed "rsi 6 should also be present"; the overlay''s third RSI).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_6            IS 'PERIOD-INVARIANT — the RSI(6)''s shifted trailing-252-row 98th-percentile bar (the primary top-2% bar).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high_6         IS 'PERIOD-INVARIANT — the RSI(6)''s recent-high state (the mirror of recent_high_30 at the fastest window). 0 before the bar warms up.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_h2_6         IS 'PERIOD-INVARIANT — the lattice: the RSI(6)''s shifted trailing-252-row top-2% bar (mapped to ybar_h2_w6).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_l2_6         IS 'PERIOD-INVARIANT — the lattice: the RSI(6)''s shifted trailing-252-row bottom-2% bar (mapped to ybar_l2_w6).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high2_6        IS 'PERIOD-INVARIANT — the lattice: 1 = the RSI(6) at/over its top-2% bar, 0 = otherwise (mapped to yhi2_w6).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low2_6         IS 'PERIOD-INVARIANT — the lattice: 1 = the RSI(6) at/under its bottom-2% bar, 0 = otherwise (mapped to ylo2_w6).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high_ent2_6    IS 'PERIOD-INVARIANT — the lattice: the recent_high2_6 state''s 0→1 entry edge (read as yhie2_w6).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low_ent2_6     IS 'PERIOD-INVARIANT — the lattice: the recent_low2_6 state''s 0→1 entry edge (read as yloe2_w6).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_h5_6         IS 'PERIOD-INVARIANT — the lattice: the RSI(6)''s shifted trailing-252-row top-5% bar (mapped to ybar_h5_w6).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_l5_6         IS 'PERIOD-INVARIANT — the lattice: the RSI(6)''s shifted trailing-252-row bottom-5% bar (mapped to ybar_l5_w6).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high5_6        IS 'PERIOD-INVARIANT — the lattice: 1 = the RSI(6) at/over its top-5% bar, 0 = otherwise (mapped to yhi5_w6).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low5_6         IS 'PERIOD-INVARIANT — the lattice: 1 = the RSI(6) at/under its bottom-5% bar, 0 = otherwise (mapped to ylo5_w6).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high_ent5_6    IS 'PERIOD-INVARIANT — the lattice: the recent_high5_6 state''s 0→1 entry edge (read as yhie5_w6).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low_ent5_6     IS 'PERIOD-INVARIANT — the lattice: the recent_low5_6 state''s 0→1 entry edge (read as yloe5_w6).';

-- The LONG RSI windows (2026-12-16, the debt-window study
-- temp_scripts/debt_stm_stats_study_2026-12-16.py — same shapes as the
-- 30/25/6 blocks; only the window differs).
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_60               IS 'PERIOD-INVARIANT — Wilder RSI(60) of the YIELD LEVEL per session, the LONG window (2026-12-16, user-directed "study ma spread stats audit … re-adjust the time … for debt is less volatile" — the debt-window study: the recent-high entries here measure +13.3 bp above carry on credit >=1Y, hit 73%, vs the equity grid''s +7.6-8.4).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_60           IS 'PERIOD-INVARIANT — the RSI(60)''s own trailing-252-row 98th-percentile bar SHIFTED one row (min 120) — point-in-time.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high_60        IS 'PERIOD-INVARIANT — the RSI(60)''s recent-high state (the mirror of recent_high_30 at the LONG window). 0 before the bar warms up.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_h2_60        IS 'PERIOD-INVARIANT — the lattice at (60, 2): the RSI(60)''s shifted top-2% bar.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_l2_60        IS 'PERIOD-INVARIANT — the lattice at (60, 2): the shifted bottom-2% bar.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high2_60       IS 'PERIOD-INVARIANT — the lattice at (60, 2): 1 = the RSI(60) at/over its top-2% bar.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low2_60        IS 'PERIOD-INVARIANT — the lattice at (60, 2): 1 = the RSI(60) at/under its bottom-2% bar.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high_ent2_60   IS 'PERIOD-INVARIANT — the lattice at (60, 2): the recent_high2_60 state''s 0→1 entry edge.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low_ent2_60    IS 'PERIOD-INVARIANT — the lattice at (60, 2): the recent_low2_60 state''s 0→1 entry edge.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_h5_60        IS 'PERIOD-INVARIANT — the lattice at (60, 5): the RSI(60)''s shifted top-5% bar (the study''s debt-optimal cut: hit 72.8-77.3%).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_l5_60        IS 'PERIOD-INVARIANT — the lattice at (60, 5): the shifted bottom-5% bar.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high5_60       IS 'PERIOD-INVARIANT — the lattice at (60, 5): 1 = the RSI(60) at/over its top-5% bar.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low5_60        IS 'PERIOD-INVARIANT — the lattice at (60, 5): 1 = the RSI(60) at/under its bottom-5% bar.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high_ent5_60   IS 'PERIOD-INVARIANT — the lattice at (60, 5): the recent_high5_60 state''s 0→1 entry edge.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low_ent5_60    IS 'PERIOD-INVARIANT — the lattice at (60, 5): the recent_low5_60 state''s 0→1 entry edge.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_90               IS 'PERIOD-INVARIANT — Wilder RSI(90) of the YIELD LEVEL per session, the LONGEST window (the same 2026-12-16 study: +15.6 bp above carry on credit >=1Y at tail 2, hit 75.1%).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_90           IS 'PERIOD-INVARIANT — the RSI(90)''s own trailing-252-row 98th-percentile bar SHIFTED one row (min 120).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high_90        IS 'PERIOD-INVARIANT — the RSI(90)''s recent-high state. 0 before the bar warms up.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_h2_90        IS 'PERIOD-INVARIANT — the lattice at (90, 2): the RSI(90)''s shifted top-2% bar.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_l2_90        IS 'PERIOD-INVARIANT — the lattice at (90, 2): the shifted bottom-2% bar.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high2_90       IS 'PERIOD-INVARIANT — the lattice at (90, 2): 1 = the RSI(90) at/over its top-2% bar.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low2_90        IS 'PERIOD-INVARIANT — the lattice at (90, 2): 1 = the RSI(90) at/under its bottom-2% bar.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high_ent2_90   IS 'PERIOD-INVARIANT — the lattice at (90, 2): the recent_high2_90 state''s 0→1 entry edge.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low_ent2_90    IS 'PERIOD-INVARIANT — the lattice at (90, 2): the recent_low2_90 state''s 0→1 entry edge.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_h5_90        IS 'PERIOD-INVARIANT — the lattice at (90, 5): the RSI(90)''s shifted top-5% bar.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yrsi_bar_l5_90        IS 'PERIOD-INVARIANT — the lattice at (90, 5): the shifted bottom-5% bar.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high5_90       IS 'PERIOD-INVARIANT — the lattice at (90, 5): 1 = the RSI(90) at/over its top-5% bar.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low5_90        IS 'PERIOD-INVARIANT — the lattice at (90, 5): 1 = the RSI(90) at/under its bottom-5% bar.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_high_ent5_90   IS 'PERIOD-INVARIANT — the lattice at (90, 5): the recent_high5_90 state''s 0→1 entry edge.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.recent_low_ent5_90    IS 'PERIOD-INVARIANT — the lattice at (90, 5): the recent_low5_90 state''s 0→1 entry edge.';
-- The MA TREND block (2026-12-16, the same study — "for debt ma20 can be
-- more useful than ma5 for debt is less volatile"; the debt chain
-- y>ma20>ma60>ma120 beat the equity chain y>ma5>ma20>ma60 on every read).
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yma_20                IS 'PERIOD-INVARIANT — the yield''s SMA(20) per session (min_periods 20; NULL in the warm-up). The 2026-12-16 study''s MA-trend windows 20/60/120 — the debt-sized set (ma5 crosses ~6.3x/series/yr on CGB: whipsaw).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yma_state_20          IS 'PERIOD-INVARIANT — 1 = the yield at/above its SMA(20) (the rising-yield arrangement — bond-unfriendly context), 0 = below (the yield downtrend the bond rides); 0 in the warm-up. The plain trend STATE never beat buy&hold on the CGB legs (0/9 series at every window) — context, never a shipped rule.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yma_cross_up_20       IS 'PERIOD-INVARIANT — the state''s 0→1 edge via a yield cross UP through the SMA(20) (both sessions'' SMA known).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yma_cross_dn_20       IS 'PERIOD-INVARIANT — the cross-DOWN edge (the yield leg turning down — the bond-friendly side).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yma_60                IS 'PERIOD-INVARIANT — the yield''s SMA(60).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yma_state_60          IS 'PERIOD-INVARIANT — the yield-vs-SMA(60) state (1 = at/above).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yma_cross_up_60       IS 'PERIOD-INVARIANT — the SMA(60) cross-up edge.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yma_cross_dn_60       IS 'PERIOD-INVARIANT — the SMA(60) cross-down edge.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yma_120               IS 'PERIOD-INVARIANT — the yield''s SMA(120).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yma_state_120         IS 'PERIOD-INVARIANT — the yield-vs-SMA(120) state (1 = at/above).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yma_cross_up_120      IS 'PERIOD-INVARIANT — the SMA(120) cross-up edge.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.yma_cross_dn_120      IS 'PERIOD-INVARIANT — the SMA(120) cross-down edge.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.ma_align_score        IS 'PERIOD-INVARIANT — the DEBT-SIZED ALIGNMENT CHAIN y>SMA(20)>SMA(60)>SMA(120)''s positive legs, 0..3 (y>ma20, ma20>ma60, ma60>ma120); NULL until every leg''s window warms up — 0 IS a meaningful score (the full falling-yield arrangement).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.ma_stack_ent          IS 'PERIOD-INVARIANT — the score''s 0→1 edge INTO 3 (the full bull-yield stack forms).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.ma_stack_exit         IS 'PERIOD-INVARIANT — the score''s exit from 3 — THE STUDIED TIMING STAT (the 2026-12-16 debt-window study: the stack BREAK on credit >=1Y +24.1 bp forward blend hit 86.3% t 27.7 7/7 positive years at ~2.0 flips/series/yr; the yield spike ending = the bond resuming its rally).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.ma_bear_stack_ent     IS 'PERIOD-INVARIANT — the score-0 mirror''s entry (the full falling-yield arrangement forms — the bond bull''s own stack); a definitional gauge, unmeasured.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.ma_bear_stack_exit    IS 'PERIOD-INVARIANT — the score-0 mirror''s exit (definitional gauge).';
