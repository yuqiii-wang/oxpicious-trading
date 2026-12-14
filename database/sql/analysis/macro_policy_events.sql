-- ============================================================================
--  Macro Policy Events (逆回购降息事件) — one row per 7-day reverse-repo
--  RATE STEP: how the CGB curve and the CN equity universe answered the
--  PBoC's policy-rate move, from the pre-event close.
--
--    Table: analysis.macro_policy_events
--    PK: (date) — unpartitioned, <= ~20 rows (debt_cn_us_spread precedent
--    for small unpartitioned analysis tables)
--
--  POPULATION
--    analysis.macro_analytics (Python module). Per project rule, ALL
--    INSERTs are in Python. REBUILT on every nightly run (wholesale DELETE
--    + COPY — the newest event's forward windows mature as rows arrive);
--    --force truncates like the rest. Not built by the on-demand --code
--    run (the per-index tables only).
--
--  THE SERIES END: the single 7D rate series runs through 2026-10-30; the
--  2026-11 换锚 moved the policy anchor to the OVERNIGHT reverse repo, so
--  stats.debt_omo rows past that date carry no 7D policy rate (the 1.25 on
--  2026-11-13 is the anchor switch, not a step). Events are read up to
--  analysis.macro_analytics.config.OMO_7D_SERIES_END (2026-10-30).
--
--  SOURCES (read via database/sql_views/analysis/macro_analytics/fetch/
--  templates)
--      omo_7d_rate — stats.debt_omo: the 7D reverse-repo rate (the event
--                    series; the event date = the first operation date
--                    carrying the new rate).
--      cgb_curve   — stats.debt_treasury.cb_10y (the bond leg).
--      index_bars  — stats.index_basic_stats closes for the run's code
--                    scope (the equity leg).
--
--  METRIC DEFINITIONS
--    prev_rate / new_rate / change_bp = the 7D OMO rate before / after
--                   the step (%) and 100 * (new − prev).
--    cn10_day_bp    = 100 * (cb_10y on the event date − the previous CGB
--                   row) — the same-day bond answer.
--    cn10_fwd20_bp / cn10_fwd60_bp = 100 * (cb_10y 20 / 60 CGB rows after
--                   the PRE-EVENT row − its cb_10y): the bond answer
--                   measured from the close BEFORE the event.
--    eq_day0_pct    = the universe-median return of the indices' EVENT
--                   SESSION — each index's first bar on or after the
--                   event date (a step may land on a day it did not
--                   trade; at most 14 days after), against its previous
--                   close (log %).
--    eq_fwd20_pct / eq_fwd60_pct = the universe-median index return from
--                   that pre-event close through 20 / 60 index rows after
--                   the event session.
--    n_codes        = the indices in the event-session median.
--    A forward window is NULL until it has matured.
-- ============================================================================

-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The CN market response to each 7-day reverse-repo policy-rate step (逆回购降息事件) — the rate before and after, and the CGB 10Y yield and CN equity-universe moves from the pre-event close over the event day and the next 20 and 60 sessions.
-- tags: macro, 宏观, policy, 政策, pboc, 央行, omo, 逆回购, rate cut, 降息, rate step, 政策利率, event, 事件, event study, 事件研究, cgb 10y, 国债十年, bond response, 债券反应, equity response, 股市反应, index, 指数


CREATE TABLE IF NOT EXISTS analysis.macro_policy_events (
    date               DATE          NOT NULL,  -- the first 7D operation date carrying the new rate
    prev_rate          NUMERIC(8,4)  NOT NULL,  -- the 7D OMO rate before the step, %
    new_rate           NUMERIC(8,4)  NOT NULL,  -- the 7D OMO rate after the step, %
    change_bp          NUMERIC(10,4) NOT NULL,  -- 100 * (new_rate − prev_rate)

    cn10_day_bp        NUMERIC(12,6),           -- CGB 10Y change on the event date, bp
    cn10_fwd20_bp      NUMERIC(12,6),           -- CGB 10Y change from the pre-event row through 20 CGB rows after, bp
    cn10_fwd60_bp      NUMERIC(12,6),           -- ... through 60 CGB rows after

    eq_day0_pct        NUMERIC(12,6),           -- universe-median index return of the event session (first bar on/after the event date), log %
    eq_fwd20_pct       NUMERIC(12,6),           -- universe-median index return from the pre-event close through 20 index rows after the event session
    eq_fwd60_pct       NUMERIC(12,6),           -- ... through 60 index rows after
    n_codes            INTEGER,                 -- indices in the event-session median

    CONSTRAINT pk_macro_policy_events PRIMARY KEY (date)
);

CREATE INDEX IF NOT EXISTS idx_macro_policy_events_date
    ON analysis.macro_policy_events (date);

COMMENT ON TABLE  analysis.macro_policy_events IS 'The CN market response to each 7-day reverse-repo policy-rate step (逆回购降息事件) through 2026-10-30, when the single 7D rate series ends: the rate before / after and the CGB 10Y yield and CN equity-universe median moves over the event day and the 20 / 60 sessions after it, measured from the pre-event close. Rebuilt on every analysis.macro_analytics run; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.macro_policy_events.date          IS 'The first stats.debt_omo 7D operation date carrying the new rate.';
COMMENT ON COLUMN analysis.macro_policy_events.prev_rate    IS 'The 7D OMO reverse-repo rate before the step, %.';
COMMENT ON COLUMN analysis.macro_policy_events.new_rate     IS 'The 7D OMO reverse-repo rate after the step, %.';
COMMENT ON COLUMN analysis.macro_policy_events.change_bp    IS '100 * (new_rate − prev_rate), bp.';
COMMENT ON COLUMN analysis.macro_policy_events.cn10_day_bp  IS '100 * (cb_10y on the event date − the previous CGB row), bp — the same-day bond answer.';
COMMENT ON COLUMN analysis.macro_policy_events.cn10_fwd20_bp IS '100 * (cb_10y 20 CGB rows after the pre-event row − its cb_10y), bp — the bond answer from the close before the event; NULL until matured.';
COMMENT ON COLUMN analysis.macro_policy_events.cn10_fwd60_bp IS 'The same through 60 CGB rows after the pre-event row.';
COMMENT ON COLUMN analysis.macro_policy_events.eq_day0_pct   IS 'Universe-median return of the indices EVENT SESSION — each index first bar on or after the event date (a step may land on a day it did not trade; at most 14 days after) against its previous close — log %.';
COMMENT ON COLUMN analysis.macro_policy_events.eq_fwd20_pct  IS 'Universe-median index return from that pre-event close through 20 index rows after the event session, log %; NULL until matured.';
COMMENT ON COLUMN analysis.macro_policy_events.eq_fwd60_pct  IS 'The same through 60 index rows after the event session.';
COMMENT ON COLUMN analysis.macro_policy_events.n_codes       IS 'Indices in the event-session median (those with a bar within 14 days after the event).';
