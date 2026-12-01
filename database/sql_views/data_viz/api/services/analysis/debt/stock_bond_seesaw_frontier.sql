-- Debt analytics — the SOURCE frontier of one index's stock-bond see-saw
-- series (股债跷跷板): the latest date the pipeline could write a see-saw
-- row for the index — its latest published close that also carries a
-- published 10Y CGB yield (the pipeline inner-joins the index bars and
-- the treasury curve on date) — plus the index's latest display name.
-- The Stock-Bond See-Saw page compares the frontier with the series' own
-- last row: no rows, or a last row earlier than this, means the index is
-- not built / not up to date and the page offers its on-demand build
-- button. NULL = no usable index close on record.
-- Serves GET /api/analysis/debt/stock-bond-seesaw
-- args:
--   code: value text — the index code
    SELECT f.source_last_date,
           ii.name
    FROM (SELECT MAX(b.date)::date AS source_last_date
            FROM stats.index_basic_stats b
            JOIN stats.debt_treasury t ON t.date = b.date
           WHERE b.code = {{code}}::text
             AND b.close IS NOT NULL
             AND t.cb_10y IS NOT NULL) f
    LEFT JOIN LATERAL (
        SELECT i.name
          FROM stats.index_identity i
         WHERE i.code = {{code}}::text
         ORDER BY i.date DESC
         LIMIT 1) ii ON true
