-- margins industry-stocks build — the COMPOSITION-UNION membership:
-- DISTINCT (industry_id, industry_label, stock_code) over the stock
-- compositions of every active classified index. Mirrors
-- builds.industry's POOL_UNION_TEMP_SQL member semantics (minus the
-- pool_size legs — this build has no pool axis):
--   member indices  = stats.sec_classification type='index', is_active,
--                     industry_id NOT NULL/'' (broad-market + strategy
--                     industries included, aggregated identically)
--   compositions    = ALL stats.sec_composition source_type='index'
--                     snapshots of the member index (temporal
--                     extrapolation — the current composition proxies
--                     historical membership; a member's full margin
--                     history contributes)
-- A stock in several member indices of the same industry appears ONCE
-- (DISTINCT); a stock spanning several industries appears once PER
-- industry (the fan-out the aggregation counts on). The active-rongzi
-- universe filter is applied SEPARATELY in Python (fetch_active_rongzi_codes
-- — the same admission analysis.margins applies to its stock side).
-- args: none
SELECT DISTINCT
       cls.industry_id,
       COALESCE(cls.industry_label, cls.industry_id) AS industry_label,
       sc.stock_code
FROM stats.sec_classification cls
JOIN stats.sec_composition sc
    ON sc.code = cls.code
   AND sc.source_type = 'index'
WHERE cls.type = 'index'
  AND cls.is_active = TRUE
  AND cls.industry_id IS NOT NULL
  AND cls.industry_id <> ''
  AND sc.stock_code IS NOT NULL
