-- Rise/Fall Asymmetry — one STOCK's close series (the legs chart's
-- price line; raw close — the ma-spread source convention).
-- Serves GET /api/analysis/rise-fall/close (sec_type=stock)
-- args:
--   code: value text
--   date_from: value date
    SELECT
        b.code,
        b.date,
        b.close::float8 AS close
    FROM stats.stock_basic_stats b
    WHERE b.code = {{code}}
      AND b.close IS NOT NULL
      AND b.date >= {{date_from}}
    ORDER BY b.date ASC
