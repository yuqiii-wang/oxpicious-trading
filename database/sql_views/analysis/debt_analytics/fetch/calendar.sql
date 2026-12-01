-- Debt analytics pipeline (analysis/debt_analytics) — the debt family's
-- trading calendar: the stats.debt_calendar dates the policy-rate step
-- series are carried forward over.
-- args: none
    SELECT extract(epoch from i.date)::float8 AS date_epoch
    FROM stats.debt_calendar i
    ORDER BY i.date
