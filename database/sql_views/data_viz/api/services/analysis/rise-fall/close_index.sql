-- Rise/Fall Asymmetry — one INDEX's close series (the legs chart's
-- price line; raw close, no adjustment for indices).
-- Serves GET /api/analysis/rise-fall/close (sec_type=index)
-- args:
--   code: value text
--   date_from: value date
    SELECT
        b.code,
        b.date,
        b.close::float8 AS close
    FROM stats.index_basic_stats b
    WHERE b.code = {{code}}
      AND b.close IS NOT NULL
      AND b.date >= {{date_from}}
    ORDER BY b.date ASC
