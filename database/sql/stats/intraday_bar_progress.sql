-- Table: intraday_bar_progress
--   The intraday-bar COMPLETENESS LEDGER (2026-12-08): one row per
--   (sec_type, date) carrying the latest 5-min bar time that reached the
--   asset's intraday table for that day. Maintained by the SSE price
--   stream daemon at every bar write (live loader AND CSV backfill, in
--   downloads/stream/sse/price/) with GREATEST semantics — the ledger is
--   a lower bound that only ever rises with what was actually committed.
--
--   Consumer: the daemon's CSV-backfill guard re-verified MAX(time) per
--   date by aggregating the whole intraday table EVERY 5-minute cycle
--   (monitor.sql_audit: 13.6M heap rows / 3.7s per probe over all 91
--   dates, ~7,400s of DB time) although only the newest 1-2 dates ever
--   change. The guard now reads this ledger (~91 rows, sub-ms); dates
--   missing from it bootstrap from the intraday table once.
--
--   The prepared 90-day retention prune (98_intraday_retention.sql) MUST
--   delete this table's rows for the dates it prunes (the DDL there
--   carries the step) — a ledger row surviving its pruned date would
--   claim completeness for data that no longer exists.
--
--   sec_type is the label_dim SMALLINT code (etf=0 index=1 stock=2) —
--   the options streams ride their own single-date path and write no
--   ledger rows.
--
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Intraday bar completeness ledger — latest committed 5-min bar time per (sec_type, date), maintained by the SSE price stream daemon, read by the CSV backfill guard instead of full-table MAX(time) aggregation.
-- tags: intraday, completeness, progress, ledger, stream

CREATE TABLE IF NOT EXISTS stats.intraday_bar_progress (
    sec_type   SMALLINT     NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock
    date       DATE         NOT NULL,  -- trading date the row covers
    max_time   TIME         NOT NULL,  -- latest committed 5-min bar time (a rising lower bound of the intraday table's true MAX(time) for the date)
    updated_at TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_intraday_bar_progress PRIMARY KEY (sec_type, date),
    CONSTRAINT chk_intraday_bar_progress_sec_type CHECK (sec_type IN (0, 1, 2))
);

COMMENT ON TABLE stats.intraday_bar_progress IS
    'Intraday-bar completeness ledger: one row per (sec_type, date) with '
    'the latest committed 5-min bar time for that day, maintained by the '
    'SSE price stream daemon (live loader + CSV backfill) with GREATEST '
    'semantics — only ever rises, a lower bound of the intraday table''s '
    'true MAX(time). Read by the CSV-backfill completeness guard instead '
    'of aggregating the multi-GB intraday tables per cycle; dates missing '
    'from the ledger bootstrap from one bounded MAX(time) query. The '
    'retention prune must keep this table aligned with the dates it '
    'prunes (98_intraday_retention.sql).';

COMMENT ON COLUMN stats.intraday_bar_progress.sec_type IS
    'Security type as its static.label_dim (''sec_type'' domain) SMALLINT '
    'code: 0 = etf, 1 = index, 2 = stock — the three SSE bar streams; the '
    'options streams use their own single-date completeness path.';
