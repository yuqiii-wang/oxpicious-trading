-- Debt analytics — the indices that HAVE equity-premium rows in
-- analysis.debt_equity_premium (the 10 study indices), with the latest
-- display name on or before each one's last row.
-- Serves GET /api/analysis/debt/equity-premium/codes
-- args: none
    SELECT e.code,
           ii.name,
           e.first_date,
           e.last_date,
           e.n_dates
    FROM (SELECT ep.code,
                 min(ep.date) AS first_date,
                 max(ep.date) AS last_date,
                 count(*)     AS n_dates
            FROM analysis.debt_equity_premium ep
           GROUP BY ep.code) e
    JOIN LATERAL (
        SELECT i.name
          FROM stats.index_identity i
         WHERE i.code = e.code AND i.date <= e.last_date
         ORDER BY i.date DESC
         LIMIT 1) ii ON true
    ORDER BY e.code
