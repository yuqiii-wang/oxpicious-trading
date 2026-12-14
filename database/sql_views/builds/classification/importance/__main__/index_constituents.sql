-- Latest stock constituents of the configured index codes (stats.sec_composition).
-- Used by builds.classification.importance to expand curated
-- include_index_constituents rules in importance_rules/stock_<rank>_rank.json
-- (e.g. 000300 沪深300, 000688 科创50).
-- args:
--   index_codes: value text[] — bare index codes whose latest constituents to return
WITH idx_latest AS (
    SELECT DISTINCT ON (code) code, snapshot_date
      FROM stats.sec_composition
     WHERE source_type = 'index'
       AND code = ANY({{index_codes}}::text[])
     ORDER BY code, snapshot_date DESC
)
SELECT sc.code AS index_code,
       sc.stock_code
  FROM stats.sec_composition sc
  JOIN idx_latest l
    ON l.code = sc.code AND l.snapshot_date = sc.snapshot_date
 WHERE sc.source_type = 'index'
 ORDER BY sc.code, sc.stock_code
