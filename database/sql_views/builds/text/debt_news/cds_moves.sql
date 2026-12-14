-- One row per (date, cds_index, tenor) DAILY MOVE of the CFETS-SHCH CDS
-- index legs the debt news build watches (stats.debt_cds, LONG grain):
-- the index level in bp and its day-over-day change in bp, plus each
-- leg's first stored day (is_first — a level baseline, not a move).
-- serves: builds.text.debt_news (the big-move detection plan).
-- args:
--   index_codes: value int[] — the cds_index label codes to watch
--   tenor_codes: value int[] — the bond_tenor label codes to watch (1y=17, 3y=19, 5y=21)
SELECT date, cds_index, tenor, index_bp AS v, dbp, is_first FROM (
    SELECT date, cds_index, tenor, index_bp,
           index_bp - lag(index_bp) OVER (
               PARTITION BY cds_index, tenor ORDER BY date) AS dbp,
           (lag(index_bp) OVER (
               PARTITION BY cds_index, tenor ORDER BY date) IS NULL) AS is_first
    FROM stats.debt_cds
    WHERE cds_index = ANY({{index_codes}}::int[])
      AND tenor = ANY({{tenor_codes}}::int[])
      AND index_bp IS NOT NULL) s
ORDER BY date, cds_index, tenor
