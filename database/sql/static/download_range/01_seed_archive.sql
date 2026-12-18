-- ----------------------------------------------------------------------------
--  Seed: the 'archive' row of static.download_range — THE download backfill
--  horizon every download archive task follows (see download_range.sql).
--  Re-appliable (per-scope DELETE + INSERT). 2026-12-15: range start moved
--  2020-01-01 → 2018-01-01 (user-directed).
-- ----------------------------------------------------------------------------

DELETE FROM static.download_range WHERE range_key = 'archive';

INSERT INTO static.download_range (range_key, document) VALUES
    ('archive', $json${
        "start": "2018-01-01",
        "recent_years": 1
    }$json$);
