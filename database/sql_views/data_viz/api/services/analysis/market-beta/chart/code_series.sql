-- Market-beta chart by code — per-index close series + latest stock_num for
-- ONE index (strategy-primary indices without an industry_id). Serves the
-- by-code variant of GET /api/analysis/market-beta chart.
-- The stock_counts CTE is MATERIALIZED and the per-code latest pick is a
-- single DISTINCT ON pass joined plainly (see industry_series.sql — the
-- former inline-into-LATERAL shape re-ran the whole GROUP BY per output row).
-- args:
--   code: value text — the index code (bare, exchange suffix stripped)
    WITH stock_counts AS MATERIALIZED (
        SELECT code, snapshot_date,
               COUNT(DISTINCT stock_code) AS stock_num
        FROM stats.sec_composition
        WHERE source_type = 'index'
        GROUP BY code, snapshot_date
    ),
    latest_counts AS (
        SELECT DISTINCT ON (code) code, stock_num
        FROM stock_counts
        ORDER BY code, snapshot_date DESC
    )
    SELECT
      sc.code,
      COALESCE(sc.name, '') AS name,
      sc.exchange,
      ib.date,
      ib.close,
      lc.stock_num
    FROM stats.sec_classification sc
    JOIN stats.index_basic_stats ib
      ON ib.code = sc.code
    LEFT JOIN latest_counts lc
      ON lc.code = sc.code
    WHERE sc.type = 'index'
      AND sc.code = {{code}}::text
    ORDER BY ib.date ASC
