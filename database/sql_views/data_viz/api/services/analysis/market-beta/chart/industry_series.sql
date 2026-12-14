-- Market-beta chart — per-index close series + latest stock_num for ONE
-- industry, composition-only filter (indices without any composition
-- snapshot are excluded entirely). Serves GET /api/analysis/market-beta chart.
-- The stock_counts CTE is MATERIALIZED and the per-code latest pick is a
-- single DISTINCT ON pass joined plainly: the former inline-into-LATERAL
-- shape re-ran the whole GROUP BY once per output row (30,519 loops per
-- call — monitor.sql_audit 13.3s avg; the rewrite measures 787ms with
-- identical rows).
-- args:
--   industry_id: value text — the industry to list member indices for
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
      AND sc.is_active = TRUE
      AND sc.industry_id = {{industry_id}}::text
      AND EXISTS (
          SELECT 1 FROM stats.sec_composition sc3
          WHERE sc3.code = sc.code AND sc3.source_type = 'index'
      )
    ORDER BY sc.code, ib.date ASC
