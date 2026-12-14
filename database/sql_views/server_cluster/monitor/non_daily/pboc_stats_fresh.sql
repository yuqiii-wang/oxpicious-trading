-- Non-daily check — the PBoC monthly statistics build's frontier: the
-- newest month-end carried by the family (stats.pboc_monthly_identity +
-- the five stats.pboc_* satellites — the max over all six, so a table
-- that dropped behind is not masked by the identity alone) vs today.
-- Each monthly pass lands the publication one month up, so the frontier
-- ages to ~60 days right before a pass and resets to ~31 after it; the
-- checker applies its max_age_days threshold to age_days (65 = a pass
-- did not advance the tables). Serves builds.pboc_stats (NonDailyOps,
-- server_cluster/monitor/non_daily.py).
-- args: none
WITH frontier AS (
    SELECT max(date) AS d FROM stats.pboc_monthly_identity
    UNION ALL SELECT max(date) FROM stats.pboc_afre_flow
    UNION ALL SELECT max(date) FROM stats.pboc_afre_stock
    UNION ALL SELECT max(date) FROM stats.pboc_depository_corp_survey
    UNION ALL SELECT max(date) FROM stats.pboc_official_reserve
    UNION ALL SELECT max(date) FROM stats.pboc_overseas_rmb_assets
)
SELECT COUNT(d)        AS n_rows,
       MAX(d)          AS last_updated_at,
       COALESCE(EXTRACT(EPOCH FROM (now() - MAX(d))) / 86400.0, 1000000000) AS age_days
  FROM frontier
