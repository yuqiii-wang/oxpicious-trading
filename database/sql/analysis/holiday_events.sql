-- ============================================================================
--  Holiday / weekend study — MARKET CLOSURES. One row per closure of the
--  A-share market inside the published calendar's coverage: the plain
--  weekend, a short public-holiday closure, or a long one. The events
--  the per-session study (analysis.holiday_days /
--  analysis.holiday_study_days) measures the sessions around.
--
--    Table: analysis.holiday_events
--    PK: (start_date) — unpartitioned (~60 rows/year: the 52 weekends +
--    the public-holiday closures; the market_participation precedent for
--    small unpartitioned analysis tables)
--
--  TAXONOMY (kind — static.label_dim 'holiday_kind'; user-directed
--  2026-12-13 "separate to categorize weekend, short holiday, and long
--  holiday, where for long holiday, if two short holidays have interval
--  less than 5d, should consider it as a long holiday for people can
--  take leaves to make it a long holiday and be less vigilant"):
--    weekend        the plain Sat-Sun closure — no closed session. Its
--                   sessions are read off the WEEKDAY (analysis
--                   .holiday_days.weekday: 4 = the eve, 0 = the first
--                   session back), so a weekend row is only the calendar
--    short_holiday  a public-holiday closure with 1..4 closed sessions
--                   (元旦 / 清明 / 端午 / 中秋, the 5-day 劳动节)
--    long_holiday   5+ closed sessions (the 春节 / 国庆 golden weeks), OR
--                   two holiday closures with FEWER THAN 5 SESSIONS
--                   between them: people take leave to bridge them into
--                   one long break, so the whole span is ONE long-holiday
--                   EVENT (blocks = 2+) whose pre-window runs to the
--                   first block and whose post-window starts after the
--                   last (2026 中秋 -> 国庆, 3 sessions apart)
--
--  POPULATION
--    analysis.holiday_study (weekly). The closures are derived from the
--    project calendar (_common._holidays_and_weekdays — the published
--    CN_HOLIDAYS table): every maximal run of consecutive non-trading
--    days between two calendar sessions is one closure. The table is
--    re-derived whole on every run — the calendar grows each January
--    when the State Council publishes the next year's schedule.
--
--  FESTIVAL (name — static.label_dim 'holiday_name') is rule-named off
--  the closure's calendar span: contains Oct-1 -> national_day, Jan-1 ->
--  new_year, May-1 -> labour_day, Apr 4..6 -> qingming, a Jan-Feb golden
--  week -> spring_festival, a May-20..Jun closure -> dragon_boat, a
--  September one -> mid_autumn; NULL = a weekend, or a closure no rule
--  names. A bridged event carries its FIRST block's festival in name and
--  its LAST block's in name_to.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Every closure of the A-share market — the plain weekend, a short public-holiday break, or a long golden week including two holidays bridged by a few sessions — with its festival and how many sessions it closes.
-- tags: holiday, 假期, 节假日, weekend, 周末, long holiday, 长假, short holiday, 小长假, golden week, 黄金周, spring festival, 春节, national day, 国庆, market closure, 休市, trading calendar, 交易日历, pre-holiday, 节前, post-holiday, 节后, 持币过节, 持股过节

CREATE TABLE IF NOT EXISTS analysis.holiday_events (
    start_date        DATE         NOT NULL,  -- first closed calendar day (PK)
    end_date          DATE         NOT NULL,  -- last closed calendar day
    kind              SMALLINT     NOT NULL,  -- label code (static.label_dim 'holiday_kind'): 0=weekend 1=short_holiday 2=long_holiday
    name              SMALLINT,               -- label code (static.label_dim 'holiday_name'): the festival; NULL = weekend / unnamed
    name_to           SMALLINT,               -- label code (static.label_dim 'holiday_name'): a bridged event's LAST block's festival; NULL otherwise
    calendar_days     INTEGER      NOT NULL,  -- closed calendar days, summed over the event's blocks
    closed_sessions   INTEGER      NOT NULL,  -- weekdays the market sat out, summed over the event's blocks
    blocks            SMALLINT     NOT NULL DEFAULT 1,  -- holiday closures joined into this event (1 = a single closure)
    span_days         INTEGER      NOT NULL,  -- end_date - start_date + 1 (a bridged event's span includes the sessions between its blocks)
    prev_session      DATE         NOT NULL,  -- the last session BEFORE the closure — its eve
    next_session      DATE         NOT NULL,  -- the first session AFTER the closure

    CONSTRAINT pk_holiday_events PRIMARY KEY (start_date),
    CONSTRAINT chk_holiday_events_kind CHECK (kind IN (0, 1, 2))  -- label codes: 0=weekend 1=short_holiday 2=long_holiday
);

-- holiday-only lists + the upcoming-closure read (kind, start_date)
CREATE INDEX IF NOT EXISTS idx_holiday_events_kind_start
    ON analysis.holiday_events (kind, start_date);

COMMENT ON TABLE  analysis.holiday_events IS
    'Market closures of the A-share market, one row each: the plain weekend, a short public-holiday closure, or a long one (a golden week, or two holidays bridged by fewer than 5 sessions into one long break). Derived whole on every analysis.holiday_study run from the project trading calendar; the sessions around them are measured in analysis.holiday_days / analysis.holiday_study_days.';
COMMENT ON COLUMN analysis.holiday_events.start_date IS
    'First closed calendar day of the event (PK). A bridged event starts at its FIRST block.';
COMMENT ON COLUMN analysis.holiday_events.end_date IS
    'Last closed calendar day of the event. A bridged event ends at its LAST block.';
COMMENT ON COLUMN analysis.holiday_events.kind IS
    'Closure class, static.label_dim (''holiday_kind'') SMALLINT code: 0 = weekend (the plain Sat-Sun closure, no closed session), 1 = short_holiday (1..4 closed sessions), 2 = long_holiday (5+ closed sessions, or two holiday closures bridged by fewer than 5 sessions).';
COMMENT ON COLUMN analysis.holiday_events.name IS
    'The festival, static.label_dim (''holiday_name'') SMALLINT code: 0 = new_year 元旦, 1 = spring_festival 春节, 2 = qingming 清明, 3 = labour_day 劳动节, 4 = dragon_boat 端午, 5 = mid_autumn 中秋, 6 = national_day 国庆. NULL = a weekend closure, or a public-holiday closure no naming rule matches. A bridged event carries its FIRST block''s festival.';
COMMENT ON COLUMN analysis.holiday_events.name_to IS
    'static.label_dim (''holiday_name'') code of a bridged event''s LAST block (中秋 -> 国庆); NULL for every single-block event.';
COMMENT ON COLUMN analysis.holiday_events.calendar_days IS
    'Closed calendar days of the event, summed over its blocks (a bridged event does not count the sessions between its blocks).';
COMMENT ON COLUMN analysis.holiday_events.closed_sessions IS
    'Weekdays the market sat out, summed over the event''s blocks — the sessions an investor cannot trade. 0 = a weekend; 1..4 = short_holiday; 5+ = long_holiday (a bridged pair is long_holiday by the bridging rule whatever this sum).';
COMMENT ON COLUMN analysis.holiday_events.blocks IS
    'How many public-holiday closures make up the event: 1 for a single closure, 2+ when the bridging rule joined them.';
COMMENT ON COLUMN analysis.holiday_events.span_days IS
    'end_date - start_date + 1 in calendar days. For a bridged event the span includes the sessions between its blocks.';
COMMENT ON COLUMN analysis.holiday_events.prev_session IS
    'The last trading session BEFORE the closure — its eve (the pre-holiday session).';
COMMENT ON COLUMN analysis.holiday_events.next_session IS
    'The first trading session AFTER the closure.';
