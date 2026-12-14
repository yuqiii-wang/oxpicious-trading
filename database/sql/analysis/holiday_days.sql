-- ============================================================================
--  Holiday / weekend study — SESSION CONTEXT. One row per trading session
--  of the published calendar: where the session sits relative to the
--  next and the previous public-holiday event (analysis.holiday_events)
--  and to the weekend. Pure calendar — no prices — so any per-security
--  table joins it ON date to learn a session's holiday position.
--
--    Table: analysis.holiday_days
--    PK: (date) — unpartitioned (~243 rows/year)
--
--  THE WEEKEND is periodic, so it is carried by the WEEKDAY:
--    weekday 4 (Fri) = the eve of the coming weekend, the last session
--    before it; weekday 0 (Mon) = the first session back. The weekend
--    "T-k / T+k" offsets are the weekday: T-k is weekday 5-k, T+k is
--    weekday k-1 (k = 1..5).
--
--  THE HOLIDAYS are events, so they are carried by OFFSETS in sessions:
--    to_*    the NEXT public-holiday event — to_offset = 1 on its eve
--            (the last session before it), 2 the session before that …
--    from_*  the PREVIOUS public-holiday event — from_offset = 1 on the
--            first session back, 2 the one after …
--    A bridged long-holiday event (analysis.holiday_events.blocks > 1)
--    is ONE event: to_offset counts down to its FIRST block, from_offset
--    counts up from its LAST block, and the sessions in between are
--    flagged in_long_span — they belong to neither window and every
--    study view leaves them out.
--
--  POPULATION
--    analysis.holiday_study (weekly): re-derived whole on every run from
--    the project calendar, every session of the calendar's coverage
--    including the ones still ahead.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each trading session's position in the holiday calendar — how many sessions before the next public holiday and after the previous one, and whether it leads into or follows a weekend.
-- tags: holiday, 假期, 节假日, weekend, 周末, session context, 交易日位置, pre-holiday, 节前, post-holiday, 节后, eve, 假期前夜, sessions to holiday, trading calendar, 交易日历, weekday, 星期, long holiday, 长假

CREATE TABLE IF NOT EXISTS analysis.holiday_days (
    date          DATE     NOT NULL,             -- the trading session (PK)
    weekday       SMALLINT NOT NULL,             -- 0 = Mon .. 4 = Fri
    to_kind       SMALLINT,                      -- label code (static.label_dim 'holiday_kind'): the NEXT holiday event's class; NULL = none left in the calendar coverage
    to_name       SMALLINT,                      -- label code (static.label_dim 'holiday_name'): its festival
    to_offset     INTEGER,                       -- sessions through that event's eve, inclusive: 1 = the eve
    to_start      DATE,                          -- that event's analysis.holiday_events.start_date
    from_kind     SMALLINT,                      -- label code (static.label_dim 'holiday_kind'): the PREVIOUS holiday event's class; NULL = none before
    from_name     SMALLINT,                      -- label code (static.label_dim 'holiday_name'): its festival
    from_offset   INTEGER,                       -- sessions since that event ended: 1 = the first session back
    from_start    DATE,                          -- that event's analysis.holiday_events.start_date
    in_long_span  BOOLEAN  NOT NULL DEFAULT FALSE, -- the session lies between the blocks of a bridged long-holiday event

    CONSTRAINT pk_holiday_days PRIMARY KEY (date),
    CONSTRAINT chk_holiday_days_weekday CHECK (weekday BETWEEN 0 AND 4)
);

COMMENT ON TABLE  analysis.holiday_days IS
    'Each trading session''s position in the holiday calendar (pure calendar, no prices): the weekday that places it against the weekend (4 = the eve, 0 = the first session back), the class / festival / session-offset of the NEXT and the PREVIOUS public-holiday event, and whether the session sits inside a bridged long-holiday span. Re-derived whole on every analysis.holiday_study run; join ON date.';
COMMENT ON COLUMN analysis.holiday_days.date IS
    'The trading session (PK).';
COMMENT ON COLUMN analysis.holiday_days.weekday IS
    'Day of week, 0 = Monday .. 4 = Friday. The weekend closure is read off it: 4 = the eve (the last session before the weekend), 0 = the first session back; the weekend T-k session is weekday 5-k and T+k is weekday k-1.';
COMMENT ON COLUMN analysis.holiday_days.to_kind IS
    'Class of the NEXT public-holiday event, static.label_dim (''holiday_kind'') SMALLINT code (0 weekend / 1 short_holiday / 2 long_holiday — never 0 here, weekends are not events). NULL = the calendar coverage holds no further holiday.';
COMMENT ON COLUMN analysis.holiday_days.to_name IS
    'Festival of the NEXT public-holiday event, static.label_dim (''holiday_name'') SMALLINT code; NULL when to_kind is.';
COMMENT ON COLUMN analysis.holiday_days.to_offset IS
    'Sessions from today through the next public-holiday event''s eve, inclusive: 1 = the eve (the last session before it), 2 = the session before the eve … For a bridged event it counts down to its FIRST block.';
COMMENT ON COLUMN analysis.holiday_days.to_start IS
    'analysis.holiday_events.start_date of the next public-holiday event.';
COMMENT ON COLUMN analysis.holiday_days.from_kind IS
    'Class of the PREVIOUS public-holiday event, static.label_dim (''holiday_kind'') SMALLINT code; NULL = the calendar coverage holds no earlier holiday.';
COMMENT ON COLUMN analysis.holiday_days.from_name IS
    'Festival of the PREVIOUS public-holiday event, static.label_dim (''holiday_name'') SMALLINT code; NULL when from_kind is.';
COMMENT ON COLUMN analysis.holiday_days.from_offset IS
    'Sessions since the previous public-holiday event ended: 1 = the first session back, 2 = the one after … For a bridged event it counts up from its LAST block.';
COMMENT ON COLUMN analysis.holiday_days.from_start IS
    'analysis.holiday_events.start_date of the previous public-holiday event.';
COMMENT ON COLUMN analysis.holiday_days.in_long_span IS
    'TRUE on the sessions BETWEEN the blocks of a bridged long-holiday event (people took leave to join the two holidays): they are neither its pre- nor its post-window, and every study statistic leaves them out.';
