-- Holder reports index — per security, the report dates that carry
-- holder rows, with per-date row counts and the list types present.
-- Serves GET /api/sec-holders/reports (the page's date switcher).
-- args:
--   code_pred: fragment — "code = ANY($1::text[])"
SELECT code,
       report_date::text AS report_date,
       COUNT(*)          AS n_holders,
       array_agg(DISTINCT list_type ORDER BY list_type) AS list_types,
       array_agg(DISTINCT source ORDER BY source)      AS sources
  FROM stats.sec_holder_positions
 WHERE {{code_pred}}
 GROUP BY code, report_date
 ORDER BY code, report_date DESC
