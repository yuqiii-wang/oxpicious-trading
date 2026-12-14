-- Global min/max dates of stats.v_pboc_monthly (not just the filtered
-- range) so the frontend can show the complete date range. Serves
-- GET /api/pboc/stats.
-- args: (none)
SELECT MIN(date) AS min_date, MAX(date) AS max_date FROM stats.v_pboc_monthly
