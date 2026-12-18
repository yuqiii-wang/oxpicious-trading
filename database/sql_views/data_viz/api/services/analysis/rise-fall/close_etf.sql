-- Rise/Fall Asymmetry — one ETF's ADJUSTED close series (the legs
-- chart's price line; COALESCE(adj_close, close) — the ma-spread source
-- convention, so dividend weeks do not read as falls).
-- Serves GET /api/analysis/rise-fall/close (sec_type=etf)
-- args:
--   code: value text
--   date_from: value date
    SELECT
        b.code,
        b.date,
        COALESCE(a.adj_close, b.close)::float8 AS close
    FROM stats.etf_basic_stats b
    LEFT JOIN stats.etf_adjustment a
           ON a.date = b.date AND a.code = b.code
    WHERE b.code = {{code}}
      AND b.close IS NOT NULL
      AND b.date >= {{date_from}}
    ORDER BY b.date ASC
