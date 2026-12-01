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
--    yrsi_<w>       = Wilder RSI(w) of the YIELD LEVEL, w ∈ {30, 25}
--                    (the analysis.trends kernel — the mov_rsi
--                    contract; the debt-specific windows 30 primary /
--                    25 secondary, not the equity grid).
--    yrsi_bar_<w>   = the RSI's trailing-252-row 98th-pct bar SHIFTED
--                    one row (min 120 — point-in-time, no look-ahead).
--    recent_high_<w> = 1 = yrsi_<w> >= yrsi_bar_<w> (the yield
--                    RECENTLY HIGH — BUY the bond), 0 = otherwise
--                    (SELL); 0 before the bar warms up.
--  ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Structural roof/floor anchor lines plus the short-term signal rule of the ChinaBond yield series (treasury + credit) — per series per session per window (60-1260 published sessions), the window's top + 2nd yield highs (the roof trendline's two points, with its slope) and the mirror lows (the floor), the move and session distance from each side's last anchor, and the period-invariant rule columns: the yield's position between its trailing-year low and high, the bp distance to each extreme, and the recent-high state per Wilder RSI window (30 primary / 25 secondary vs its shifted top-2% bar — recently high = buy the bond, otherwise sell); every level is a YIELD level (a yield roof = rates stretched high = the bond at its year-low price).
-- tags: debt, 债券, roof, 压力位, floor, 支撑位, trendline, 趋势线, support, resistance, anchor, 锚点, yield, 收益率, cgb, 国债, credit curve, 信用债, donchian, channel, 通道, rates, 利率, bond tenor, 期限, range position, 区间位置, yield high, 收益率高位, yield low, 收益率低位, recent high, 近期高位, wilder rsi, signal rule, 信号规则, short term, 短期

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
    yrsi_25             NUMERIC(8,4),            -- Wilder RSI(25) of the yield level (the rule's SECONDARY window)
    yrsi_bar_25         NUMERIC(8,4),            -- the RSI(25)'s shifted top-2% bar (the mirror rule)
    recent_high_25      SMALLINT,                -- 1 = yrsi_25 >= yrsi_bar_25, 0 = otherwise; 0 before the bar warms up

    CONSTRAINT pk_debt_roof_floor_lines PRIMARY KEY (curve, tenor, date, period)
);

CREATE INDEX IF NOT EXISTS idx_debt_roof_floor_lines_series
    ON analysis.debt_roof_floor_lines (curve, tenor, date, period);

COMMENT ON TABLE  analysis.debt_roof_floor_lines IS 'Structural roof/floor anchor lines + the short-term signal rule of the ChinaBond yield series (the treasury curve at every bond tenor cb_1y..cb_30y + the 12 credit curves at every (curve, tenor) pair the source publishes — the registry derives its ladder from the sources, never a pinned list): per series per published session per window period in {60, 120, 252, 504, 756, 1260}, the window''s top + 2nd yield highs (the roof trendline''s two points) and mirror lows (the floor), each line''s per-session slope, and the move/session distance from each side''s LAST anchor — plus the PERIOD-INVARIANT rule columns (repeated per window row like yield_pct): the trailing-252 range position and bp extreme distances, and per Wilder RSI window (30 primary / 25 secondary) the yield-RSI, its shifted top-2% bar and the recent-high state (recently high = BUY the bond, otherwise SELL). A yield has no intraday range — every level is a YIELD level (%); the roof is resistance on the YIELD (rates stretched high = the bond at its year-low price). Half-split 1st anchors + constructive-gap 2nd anchors (the mov_ave_spreads_roof_and_floor_lines rule: 1st = the window 1st half''s extreme yield, 2nd searched from gap = ceil(0.20*period) sessions later with a 20-session floor, ties earliest; slope NULL when the anchors do not determine a line). Point-in-time rows maintained by missing date; rows start at a series'' FIRST published session (partial windows are legitimate — the UI captions the true length; the rule columns NULL until their windows warm up). Built by analysis.debt_analytics; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.curve               IS 'The yield series'' curve — static.debt_classification.code: ''cgb'' (treasury, stats.debt_treasury) or a ChinaBond credit-curve key (stats.debt_credit_curve via its classification row).';
COMMENT ON COLUMN analysis.debt_roof_floor_lines.tenor               IS 'The series'' tenor — the ''bond_tenor'' label code (static.label_dim; ascending maturity; every published tenor of the curve).';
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
