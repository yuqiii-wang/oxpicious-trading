-- ----------------------------------------------------------------------------
--  DOWNLOAD RANGE — the global archive date-range config for the download
--  tree (static = the seeded reference data layer: rows land only via the
--  SQL seed files under database/sql/static/, never via a pipeline writer).
--
--  ONE row per range_key; the document JSONB carries the date range that
--  ALL download archive tasks follow. The 'archive' row is THE backfill
--  horizon of the project:
--    start        the archive backfill range start (2018-01-01 since
--                 2026-12-15, user-directed; was 2020-01-01)
--    recent_years how many years short of today the archive window stops —
--                 the archive halves cover [start, today - recent_years]
--                 and the daily trend halves cover (today - recent_years,
--                 today], so the two tile [start, today] with no blind
--                 zone: trend owns the recent missing dates, archive owns
--                 the deep history.
--  Python resolves it through downloads._common.plans.ArchiveRange.load()
--  (code-side fallback constants: plans.DEFAULT_START_DATE /
--  ARCHIVE_RECENT_YEARS, used when the row or the DB is unavailable).
--  Change the horizon by editing the seed file
--  01_seed_archive.sql beside this DDL and re-applying it — never a code
--  constant.
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS static.download_range (
    range_key   TEXT        NOT NULL,
    document    JSONB       NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT pk_download_range PRIMARY KEY (range_key)
);

COMMENT ON TABLE  static.download_range              IS 'The global date-range config of the download tree — one row per range_key, the JSONB document carries the range ALL download archive tasks follow. Seeded (and re-seeded) from database/sql/static/download_range/01_seed_archive.sql — the seed file is the source of record; edit and re-apply it to change the horizon, never a code constant. Python reads it via downloads._common.plans.ArchiveRange.load (fallback = the plans module constants).';
COMMENT ON COLUMN static.download_range.range_key    IS 'The range''s name. ''archive'' = THE download backfill horizon ({"start": "2018-01-01", "recent_years": 1}).';
COMMENT ON COLUMN static.download_range.document     IS 'The range payload. For ''archive'': start = the archive backfill range start; recent_years = how many years short of today the archive window stops (archive [start, today - recent_years], trend (today - recent_years, today]).';
COMMENT ON COLUMN static.download_range.updated_at   IS 'When the seed was last applied.';
