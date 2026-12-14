-- Macro analytics — the SOURCE frontier of one index's overnight
-- pass-through series (隔夜外盘传导): the latest date the pipeline could
-- write a pass-through row for the index — its latest bar that carries a
-- close, a previous close and a REAL open (not source-estimated, not the
-- synthetic flat bar) — plus the index's latest display name. The Macro
-- page compares the frontier with the series' own last row: no rows, or a
-- last row earlier than this, means the index is not built / not up to
-- date and the page offers its on-demand build button. NULL = no usable
-- bar on record (every open estimated / synthetic).
-- Serves GET /api/analysis/macro/overnight-passthrough
-- args:
--   code: value text — the index code
    SELECT f.source_last_date,
           ii.name
    FROM (SELECT MAX(q.date)::date AS source_last_date
            FROM (SELECT b.date,
                         b.close,
                         b.open,
                         b.high,
                         b.low,
                         b.is_ohl_estimated,
                         lag(b.close) OVER (PARTITION BY b.code ORDER BY b.date) AS prev_close
                    FROM stats.index_basic_stats b
                   WHERE b.code = {{code}}::text) q
           WHERE q.close IS NOT NULL
             AND q.prev_close IS NOT NULL
             AND q.open IS NOT NULL
             AND q.open > 0
             AND q.prev_close > 0
             AND NOT q.is_ohl_estimated
             AND NOT (q.open = q.prev_close
                      AND q.high = q.low
                      AND q.low = q.close
                      AND q.open = q.close)) f
    LEFT JOIN LATERAL (
        SELECT i.name
          FROM stats.index_identity i
         WHERE i.code = {{code}}::text
         ORDER BY i.date DESC
         LIMIT 1) ii ON true
